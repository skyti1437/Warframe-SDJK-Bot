"""一次性本地紫卡 OCR worker；仅由显式配置的独立解释器执行。"""

from __future__ import annotations

import base64
import importlib
import importlib.util
import io
import json
import os
import sys
import types
from pathlib import Path

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 24_000_000
MAX_REQUEST_BYTES = 14 * 1024 * 1024
MAX_OUTPUT_BYTES = 2 * 1024 * 1024


class _WorkerError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def deny_download(*args, **kwargs):
    raise PermissionError("本地 OCR 禁止自动下载依赖或模型")


def network_guard(event, args):
    # Python 推理依赖的下载、DNS、TCP/UDP 路径均在加载模型之前封锁。
    if event in {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.gethostbyaddr",
        "socket.sendto",
        "socket.bind",
    }:
        raise PermissionError("本地 OCR worker 禁止访问网络")
    # 不允许模型依赖绕过 Python socket 发起外部下载程序。
    if event in {
        "subprocess.Popen",
        "os.system",
        "os.posix_spawn",
        "os.exec",
        "os.fork",
        "os.forkpty",
    }:
        raise PermissionError("本地 OCR worker 禁止启动其它进程")


def load_module(name, file, package=False):
    spec = importlib.util.spec_from_file_location(
        name, file, submodule_search_locations=[str(file.parent)] if package else None
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("本地 OCR 组件加载失败")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_components(root: Path):
    # 专属命名空间只存在于本次 worker；不执行插件 main 或 core/__init__，不改 sys.path。
    for name, directory in (
        ("_wf_local_plugin", root),
        ("_wf_local_plugin.core", root / "core"),
        ("_wf_local_plugin.core.commands", root / "core/commands"),
    ):
        module = types.ModuleType(name)
        module.__path__ = [str(directory)]
        module.__package__ = name
        sys.modules[name] = module
    manager = load_module("_wf_local_plugin.core.local_ocr", root / "core/local_ocr.py")
    parser = importlib.import_module("_wf_local_plugin.core.local_riven_ocr")
    return manager, parser


def read_request(stream):
    header = stream.readline(MAX_REQUEST_BYTES + 1)
    if len(header) > MAX_REQUEST_BYTES:
        raise ValueError("本地 OCR 请求超限")
    try:
        request = json.loads(header)
    except json.JSONDecodeError:
        # 旧客户端可提交含换行与缩进的 JSON 文档。
        tail = stream.read(MAX_REQUEST_BYTES - len(header) + 1)
        if len(header) + len(tail) > MAX_REQUEST_BYTES:
            raise ValueError("本地 OCR 请求超限") from None
        request = json.loads(header + tail)

    if not isinstance(request, dict):
        raise ValueError("本地 OCR 请求格式无效")
    model_dir = request.get("model_dir")
    if not isinstance(model_dir, str) or not model_dir or "\0" in model_dir:
        raise ValueError("本地 OCR 模型目录无效")
    if set(request) == {"model_dir", "image_bytes"}:
        size = request["image_bytes"]
        if type(size) is not int or not 0 < size <= MAX_IMAGE_BYTES:
            raise ValueError("图片不能为空且不能超过 10MiB")
        if len(header) + size > MAX_REQUEST_BYTES:
            raise ValueError("本地 OCR 请求超限")
        image = stream.read(size)
        if len(image) != size or stream.read(1):
            raise ValueError("图片长度与声明不符")
    elif set(request) == {"model_dir", "image"}:
        trailing = stream.read(MAX_REQUEST_BYTES - len(header) + 1)
        if len(header) + len(trailing) > MAX_REQUEST_BYTES or trailing.strip():
            raise ValueError("本地 OCR 请求含多余数据")
        image = base64.b64decode(request["image"], validate=True)
        if not image or len(image) > MAX_IMAGE_BYTES:
            raise ValueError("图片不能为空且不能超过 10MiB")
    else:
        raise ValueError("本地 OCR 请求格式无效")
    return model_dir, image


def decode_image(image_bytes):
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(image_bytes), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise _WorkerError("image_pixels")
            orientation = source.getexif().get(274, 1)
            oriented = ImageOps.exif_transpose(source)
            if "A" not in oriented.getbands() and "transparency" not in oriented.info:
                return oriented.convert("RGB"), orientation

            # 用不透明背景合成可见像素，防止全透明 RGB 被当成卡面文字。
            rgba = oriented.convert("RGBA")
            image = Image.new("RGB", rgba.size)
            image.paste(rgba, mask=rgba.getchannel("A"))
            return image, orientation
    except Image.DecompressionBombError as exc:
        raise _WorkerError("image_pixels") from exc
    except (OSError, SyntaxError) as exc:
        raise _WorkerError("invalid_image") from exc


def recognize(model_dir, image_bytes):
    model_dir = Path(model_dir)
    root = Path(__file__).resolve().parent.parent
    if not model_dir.is_absolute() or model_dir.resolve().is_relative_to(root):
        raise _WorkerError("model_directory")

    from PIL import Image

    image, orientation = decode_image(image_bytes)
    manager, parser = load_components(root)
    # 在导入 OCR 前再校验实际模型；检查通过不等于将来文件永远不变。
    try:
        paths = manager.checked_models(model_dir)
    except manager._OCRCheckError as exc:
        raise _WorkerError(exc.code) from exc
    from rapidocr import RapidOCR
    from rapidocr.utils.download_file import DownloadFile
    import cv2

    DownloadFile.run = staticmethod(deny_download)
    cv2.setNumThreads(2)
    params = {
        "Global.log_level": "warning",
        "Global.text_score": 0.0,
        "Global.model_root_dir": str(model_dir),
        "Det.model_path": paths["PP-OCRv6_det_small.onnx"],
        "Rec.model_path": paths["PP-OCRv6_rec_small.onnx"],
        "Cls.model_path": paths["ch_ppocr_mobile_v2.0_cls_mobile.onnx"],
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.use_coreml": False,
        "EngineConfig.onnxruntime.use_cuda": False,
        "EngineConfig.onnxruntime.use_dml": False,
        "EngineConfig.onnxruntime.use_cann": False,
    }
    ocr = RapidOCR(params=params)
    # 显式确认每个会话只运行 CPU；若上游配置语义变化则失败关闭。
    for part in (ocr.text_det, ocr.text_cls, ocr.text_rec):
        if part is not None and part.session.session.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("本地 OCR 仅允许 CPUExecutionProvider")

    def read(view, *, origin=(0, 0), scale=1.0):
        observed = ocr(view)
        rows = []
        if observed.boxes is not None:
            for index, (box, text, score) in enumerate(
                zip(observed.boxes, observed.txts, observed.scores, strict=True)
            ):
                quad = [[x / scale + origin[0], y / scale + origin[1]] for x, y in box.tolist()]
                rows.append({"id": index, "quad": quad, "text": str(text), "score": float(score)})
        return parser.analyze_raw(
            {
                "width": image.width,
                "height": image.height,
                "orientation": orientation,
                "rows": rows,
            }
        )

    result = read(image)
    result["OCR_calls"] = 1
    region = result.get("candidate", {}).get("region")
    if result.get("recognition_state") == "partial" and region:
        from _wf_local_plugin.core.local_riven_ocr.replay_logic import confirm_local_reads

        box = tuple(round(value) for value in region)
        crop = image.crop(box)
        # 全部卡区使用同一尺寸规则，不按卡名或引擎结果调参数。
        scale = max(1.0, min(3.0, 960 / crop.height, 1600 / crop.width))
        size = (round(crop.width * scale), round(crop.height * scale))
        secondary = read(crop.resize(size, Image.Resampling.LANCZOS), origin=box[:2], scale=scale)
        result = confirm_local_reads(result, secondary)
        result["local_verification"].update(crop_box=list(box), scale=scale)
        result["OCR_calls"] = 2
    return result


def main():
    # 原生库也可能向 fd 1 写日志；协议保留单独 fd，其余日志定向 stderr。
    descriptor = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    with os.fdopen(descriptor, "w", encoding="utf-8") as protocol:
        sys.addaudithook(network_guard)
        try:
            try:
                request = read_request(sys.stdin.buffer)
            except (TypeError, ValueError, RecursionError) as exc:
                raise _WorkerError("protocol_error") from exc
            result = recognize(*request)
            output = json.dumps(result, ensure_ascii=False, allow_nan=False)
            if len(output.encode("utf-8")) + 1 > MAX_OUTPUT_BYTES:
                raise _WorkerError("output_limit")
            protocol.write(output + "\n")
        except Exception as exc:
            code = exc.code if isinstance(exc, _WorkerError) else "worker_failed"
            protocol.write(json.dumps({"status": "local_error", "code": code}) + "\n")
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
