"""正式繁中资产的离线安装、词源与字体交付验收。"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from asset_pack_cases import DATA, PRODUCTION_PACK_RELEASES, import_pack, offline
from edition import MODERN, enable_fixture_push
from test_message_output import Event, Image, Plain, plugin

from core import asset_packs, de_worldstate, i18n, render
from core.commands.base import Action, Reply
from core.game_terms import term
from core.parser import (
    ALIAS_TO_COMMAND,
    COMMAND_ALIASES,
    EN_ALIAS_TO_COMMAND,
    command_word,
    parse,
    parse_fissure_filter,
    parse_wm,
    validate_command_catalog,
)
from core.push import PushDaemon
from core.store import Subscription, SubscriptionStore
from core.webpanel import WebPanel, _panel_sample, panel_catalog, subscriptions
from scripts.build_tc_locale import validate_panel, visible_panel_rows

ASSETS = os.environ.get("SDJK_AUDIT_PACKS")
TC_ARCHIVE = PRODUCTION_PACK_RELEASES["locale-tc"][1]
PAGE = DATA.parents[1] / "pages/sdjk/index.html"

PANEL_NODE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const [html, reviewed, expected, scenario, fixture] = JSON.parse(fs.readFileSync(0, "utf8"));
function segment(start, end) {
  const offset = html.indexOf(start);
  const stop = html.indexOf(end, offset);
  assert.ok(offset >= 0 && stop > offset, start);
  return html.slice(offset, stop);
}
const modern = html.includes("const labUI = (() => {");
const runtime = segment("  const copy = {", "  function localeAttributes(");
const business = [
  ...(modern ? [
    segment("  const T = (cn, en, tc = cn)", "  const norm = value"),
    "const labUI = {T, language(){}}, opsDesk = {language(){}}, themeMedia = {sync(){},sample(){}}, dashboardPalette = {language(){}};",
    "const updateThemeContrast = () => {};",
  ] : []),
  segment("  function localeAttributes(", "  function localize("),
  segment("  const COMM =", "  const COMM_FAILURE"),
  segment("  const subsOpen =", html.includes("return { renderPush, armed, subsQuery, renderSubs }") ? "  return { renderPush," : "  // —— 设置 ——"),
  // Include the real link controls referenced by the packaged About page.
  segment("  function kvRows(", '  window.addEventListener("hashchange", route);'),
  segment("  async function busy(", '  $("reload").onclick'),
  segment("  let enginePoll =", html.includes("return { stopEnginePoll,") ? "  return { stopEnginePoll," : '  $("discard").onclick'),
  segment('  const panelLocale = $("panelLocale")', "  async function choosePanelLanguage("),
  segment("  const TH = { meta:", "  function themeColors("),
  segment("  function schedulePreview(", "  function slotRow("),
  segment("  const VTASK =", "  const VNOTSENT"),
  segment("  function visionTaskText(", "  function renderLiveInfo("),
  ...(scenario === "riven_modes" ? [
    segment("  const vrChan =", "  function rmLocalSummary("),
  ] : []),
  segment("  const INT_MIN =", "  // 配置说明"),
  segment("  function markDirty()", "  // 重新读取设置时"),
].join("\n");
const document = { createTextNode: data => ({data}), documentElement: {}, visibilityState: "visible", querySelector: () => ({}) };
const el = (tag, attrs, ...children) => ({
  tag, attrs, children, addEventListener() {}, replaceChildren(...nodes) { this.children = nodes; },
  append(...nodes) { this.children.push(...nodes); }, removeAttribute(key) { delete this[key]; },
  setAttribute(key, value) { this[key] = value; },
  classList: {add() {}, remove() {}, toggle(name, force) { this[name] = force; }},
});
const elements = new Map();
const $ = id => {
  if (!elements.has(id)) elements.set(id, el(id, {}));
  return elements.get(id);
};
const signatures = new Map();
const unchanged = (key, input) => {
  const sig = JSON.stringify(input);
  if (signatures.get(key) === sig) return true;
  signatures.set(key, sig);
  return false;
};
const displayClock = null, state = {orig: {}};
const fmtTime = () => "00:00";
const armed = node => node, showErr = (error, scope) => {
  if (scope === "panelLocaleRead") $("panelLocaleRead").error = error;
  else if (error) throw error;
};
const png = "data:image/png;base64,fixture";
let previewFailure = false, scheduled, scheduledDelay, cardLang, engineFixture;
const bridge = {
  apiGet: async route => {
    if (route === "damage_engine_status") return {...engineFixture};
    if (route === "panel_language") {
      if (!fixture?.preference) throw new Error("temporary preference failure");
      return fixture.preference;
    }
    return {data_versions: {registry_total: 2, registry_status: {ok: 2}}};
  },
  apiPost: async (route, body) => {
    if (route === "damage_engine_action") {
      if (body.action === "check_release") return {...engineFixture};
      if (body.action === "install") {
        assert.equal(body.confirmed, true);
        engineFixture = {...engineFixture, running: true, install_stage: "download_bundle",
          install_progress: {done: 45, total: 100} };
        return {...engineFixture};
      }
      assert.equal(body.action, "check");
      return {ok: true, version: "1.2.3", data_revision: "abc123"};
    }
    assert.equal(route, "theme_preview");
    if (previewFailure) throw new Error("temporary preview failure");
    return fixture?.preview || {png, ms: 1, language: cardLang};
  },
};
const read = (node, localize) => {
  if (node == null) return "";
  if (typeof node === "string") node = document.createTextNode(node);
  if (node.children) return node.children.map(child => read(child, localize)).join("");
  localize(node);
  return node.data;
};
vm.runInNewContext(runtime + business + `
  const find = (node, tag) => node?.tag === tag ? node :
    node?.children?.map(child => find(child, tag)).find(Boolean);
  let opCount = 0;
  if (modern) TH.layout = "void";
  const thBody = () => modern ? {palettes: {void: {}}} : {}, updateThemeActions = () => {}, memoReset = () => {};
  const labelize = () => {}, paintLanguagePacks = () => {};
  const localize = () => { for (const element of elements.values()) read(element, localeTextNode); };
  const switchTo = lang => { locale = lang; applyLocale(); };
  const operating = async () => {
    dictionaries.tc = reviewed;
    options = [
      {id: "zh", config_value: "cn", html_lang: "zh-CN"},
      {id: "en", config_value: "en", html_lang: "en"},
      {id: "tc", config_value: "tc", html_lang: "zh-TW", layout: "traditional-chinese", pack_id: "locale-tc"},
    ];
    const contents = node => read(node, localeTextNode);
    if (scenario === "settings_validation") {
      const labelId = "field.http_timeout.label";
      const field = {key: "http_timeout", type: "int", default: 15};
      FIELDS.http_timeout = field;
      state.edits = {http_timeout: ""};
      const label = localText("HTTP 请求超时（秒）", message(labelId, {}, "en"), labelId);
      const error = el("div", {});
      const row = {
        dataset: {key: field.key}, classList: {toggle() {}},
        querySelector: selector => ({".lab": {firstChild: label}, ".def": {}, ".ferr": error}[selector]),
      };
      document.querySelectorAll = selector => selector === ".field" ? [row] : [];
      SAVEBAR.settings = ["savebar", "saveInfo", "save", "discard"];
      markDirty();
      for (const lang of ["en", "tc", "zh", "en"]) {
        locale = lang;
        const messageText = message("word.enter_an_integer", {}, lang);
        assert.equal(contents(error), messageText);
        const expectedTitle = lang === "zh" ? "HTTP 请求超时（秒）" : message(labelId, {}, lang);
        const status = contents($("saveInfo"));
        assert.ok(status.includes(expectedTitle + (lang === "en" ? ": " : "：") + messageText),
          JSON.stringify({lang, status, expectedTitle, messageText}));
        assert.equal($("save").disabled, true);
      }
      for (const [value, id] of [[0, "word.at_least_1_second"], [1.2, "word.enter_an_integer_of_0_or_greater"]])
        assert.equal(fieldError(field, value), id);
      return;
    }
    if (scenario === "riven_modes") {
      const keys = ["local", "local_fallback", "single", "dual"];
      const revision = "a".repeat(64);
      const snapshot = { mode: "local_fallback", revision, blocked: false,
        reason_code: "local_fallback_selected", reason: "先使用本地 OCR，拒收后按已保存的云端偏好读取",
        basis: {local_manager: true, local_state: "enabled", local_revision: 1,
          single_ocr: true, local_fallback: true, isolated: true} };
      state.settings = {groups: [{fields: [{key: "riven_single_ocr"}]}]};
      state.orig = {riven_single_ocr: true, vision_provider_id_line: "line-fixture"};
      state.edits = {riven_single_ocr: false};
      state.vr = {at: 1, d: {riven_effective_mode: snapshot, routes: [
        {route: "riven", configured_id: "primary-fixture", selected_provider_ids: ["primary-fixture"], available: true, source_mode: "explicit"},
        {route: "line", selected_provider_ids: ["line-fixture"], available: true, source_mode: "explicit"},
        {route: "line_recheck", available: false, source_mode: "disabled"},
      ]}};
      assert.equal(reviewed["vision.mode.local_fallback"], undefined);
      RM_OPEN.local_fallback = true;
      RM_SWITCH.pending = {mode: "local_fallback", revision};
      const box = $("vMode");
      for (const [lang, title, fit, saved, prompt, rejected] of [
        ["zh", "本地优先 + 云端兜底", "平时在本机读卡", "已保存为兜底", "仅在本地拒收", "仅本地拒收后使用"],
        ["en", "Local OCR + cloud fallback", "Read cards locally", "Saved as fallback", "only when local rejection", "Only after local rejection"],
        ["tc", "本機優先 + 雲端備援", "平時在本機讀卡", "已儲存為備援", "僅在本機結果遭拒", "僅於本機結果遭拒後使用"],
      ]) {
        switchTo(lang);
        snapshot.basis.single_ocr = true;
        renderRivenMode();
        const cards = findByClass(box, "rmCards").children;
        assert.deepEqual(Array.from(cards, card => card.attrs["data-mode"]), keys);
        assert.ok(cards[1].attrs.class.endsWith(" on"));
        assert.ok(contents(cards[1]).includes(title) && contents(cards[1]).includes(fit));
        assert.ok(contents(cards[2]).includes(saved));
        assert.ok(contents($("vAdvMode")).includes(title));
        assert.ok(contents(box).includes(rejected));
        assert.equal(rmUses(rivenMode(), "line"), false);
        snapshot.basis.single_ocr = false;
        renderRivenMode();
        assert.equal(rmUses(rivenMode(), "line"), true);
        assert.ok(contents($("vAdvMode")).includes(prompt));
        assert.ok(contents(box).includes(title) && contents(box).includes("primary-fixture"));
        if (lang === "en") assert.doesNotMatch(contents(box) + contents($("vAdvMode")), /\\p{Script=Han}/u);
        if (lang === "tc") assert.doesNotMatch(contents(box) + contents($("vAdvMode")), /[读优云设识强验进储启触词]/u);
      }
      RM_SWITCH.pending = null;
      for (const mode of keys) {
        snapshot.mode = mode;
        renderRivenMode();
        assert.equal(rivenMode().mode, mode);
        assert.equal(findByClass(box, "rmCard on").attrs["data-mode"], mode);
      }
      snapshot.mode = "local_fallback";
      snapshot.blocked = true;
      snapshot.reason_code = "fallback_channel_unavailable";
      renderRivenMode();
      assert.match(contents(box), /備援管道無法使用/);
    } else if (scenario === "external_choices") {
      applyChoices(fixture.initial);
      panelPreference = fixture.initial;
      paintLanguageChoices();
      assert.deepEqual(Array.from($("languageChoices").children, item => item.attrs["data-panel-locale"]),
        ["zh", "en", "fr", "tc"]);
      assert.equal(installableLocales.find(item => item.id === "fr").config_value, "francais");
      applyChoices(fixture.active);
      panelPreference = fixture.active;
      switchTo("fr");
      assert.equal(document.documentElement.lang, "fr-FR");
      assert.equal(document.title, "Panneau SDJK");
      assert.equal(byConfig("francais").id, "fr");
      assert.equal(catalogTranslations(fixture.catalogs, "help", row => row.label).fr, "aide");
      switchTo("tc");
      assert.equal(document.documentElement.lang, "zh-TW");
    } else if (scenario === "window") {
      state.ov = {subs: fixture};
      renderSubs(fixture);
      const expected = {
        zh: ["22:00-次日8:00 周5", "8:00-22:00", "23:00-24:00 周1/3/7", "每天19点（19:00-19:59）", "周2", "全天"],
        en: ["22:00-8:00 next day Fri", "8:00-22:00", "23:00-24:00 Mon/Wed/Sun", "daily at 19 (19:00-19:59)", "Tue", "All day"],
        tc: ["週五 22:00-次日 8:00", "8:00-22:00", "週一／三／日 23:00-24:00", "每天 19 點（19:00-19:59）", "週二", "全天"],
      };
      for (const lang of ["tc", "en", "zh", "tc"]) {
        switchTo(lang);
        const rows = find($("subs"), "tbody").children;
        assert.deepEqual(Array.from(rows, row => contents(row.children[2])), expected[lang], lang);
      }
    } else if (scenario === "filter") {
      state.ov = {subs: fixture};
      switchTo("tc");
      renderSubs(fixture);
      assert.equal($("subsFilter").hidden, false);
      const matches = () => $("subs").children.filter(group => find(group, "tbody")?.children.length === 1).length;
      for (const query of ["虛空裂縫", "裂隙", "Void Fissures", "虛空裂縫"]) {
        $("subsFilter").value = query;
        $("subsFilter").oninput();
        assert.equal(matches(), 4, query);
        assert.match(contents($("subsSummary")), /篩選出 4 筆／4 個群組/);
      }
      switchTo("en");
      assert.equal(matches(), 0, "TC display-name query while English is selected");
      switchTo("tc");
      assert.equal(matches(), 4, "active query re-evaluated after switching back");
    } else if (scenario === "engine_late_status") {
      const idle = {ok: true, backend: "portable", installed: false, running: false,
        download_supported: true, runtime: "rust-standalone", port: 8765,
        engine_ready: true, remote_configured: true};
      setEngineFixture(idle);
      engineTask(idle);
      const get = bridge.apiGet;
      const post = bridge.apiPost;
      let finish, finishCheck;
      bridge.apiGet = () => new Promise(resolve => { finish = resolve; });
      bridge.apiPost = (route, body) => body.action === "check"
        ? new Promise(resolve => { finishCheck = resolve; }) : post(route, body);
      const old = engineStatus();
      const check = $("engineCheck");
      const oldCheck = check.onclick({currentTarget: check});
      await $("engineInstall").onclick();
      finish(idle);
      finishCheck({ok: true, version: "old-check", data_revision: "old-revision"});
      await Promise.all([old, oldCheck]);
      const install = $("engineInstall");
      assert.equal(install.disabled, true);
      assert.equal(check.disabled, true);
      assert.equal(contents($("engineCheckResult")), "");
      for (const [lang, label, invalid, expectedText, full, conflict] of [
        ["zh", "部署中…", "请求参数格式无效", "请输入文本", "图片草稿已满", "其他窗口已保存 python"],
        ["en", "Deploying…", "Invalid request parameters.", "Enter text.", "Image drafts are full", "Another tab saved python"],
        ["tc", "部署中…", "請求參數格式無效", "請輸入文字", "圖片草稿已滿", "其他視窗已儲存 python"],
      ]) {
        switchTo(lang);
        assert.equal(contents(install), label);
        assert.equal(receiptText({code: "panel.invalid_request"}), invalid);
        assert.equal(receiptText({code: "field.expected_text"}), expectedText);
        assert.ok(receiptText({code: "appearance.draft_capacity"}).startsWith(full));
        assert.ok(message("ocr.draft_conflict", {fields: "python"}, lang).startsWith(conflict));
      }
      let reads = 0;
      bridge.apiGet = async () => { reads++; return idle; };
      document.visibilityState = "hidden";
      await engineStatus();
      assert.equal(reads, 0);
      document.visibilityState = "visible";
      await engineStatus();
      assert.equal(reads, 1);
      assert.equal(install.disabled, false);
      const leaving = check.onclick({currentTarget: check});
      await engineStatus();
      assert.equal(reads, 1);
      stopEnginePoll();
      finishCheck({ok: true, version: "old-check", data_revision: "old-revision"});
      await leaving;
      assert.equal(contents($("engineCheckResult")), "");
      bridge.apiGet = get;
      bridge.apiPost = post;
    } else if (scenario === "engine") {
      switchTo("tc");
      await $("engineCheck").onclick({currentTarget: $("engineCheck")});
      const expected = {tc: "已連線 · 引擎 1.2.3 · 資料 abc123", en: "Connected · Engine 1.2.3 · Data abc123",
        zh: "已连通 · 引擎 1.2.3 · 数据 abc123"};
      for (const lang of ["tc", "en", "zh", "tc"]) {
        switchTo(lang);
        assert.equal(contents($("engineCheckResult")), expected[lang]);
        assert.equal($("engineCheckResult").className, "result s-ok");
      }
      const tag = "portable-rust-5d240974ca33c5b3", version = "5d240974ca33c5b3";
      const latest = {ok: true, backend: "portable", installed: true, started: true,
        download_supported: true, runtime: "rust-standalone", release: version, port: 8765, engine_ready: true,
        available_release: tag, upgrade_available: false};
      const status = $("engineInstallState"), result = $("engineCheckResult"), install = $("engineInstall");
      const checkRelease = () => $("engineCheckRelease").onclick({currentTarget: $("engineCheckRelease")});
      const checkLatest = async () => {
        for (const [lang, label, receipt] of [
          ["zh", "已是最新", "已是最新版本（" + tag + "）"],
          ["en", "Up to date", "Up to date (" + tag + ")"],
          ["tc", "已是最新", "已是最新版本（" + tag + "）"],
        ]) {
          switchTo(lang);
          await checkRelease();
          assert.equal(contents(install), label);
          assert.ok(install.disabled);
          assert.ok(contents(status).endsWith(" · " + label));
          assert.equal(contents(result), receipt);
          assert.equal(find(status, "progress"), undefined);
        }
      };
      setEngineFixture(latest);
      await checkLatest();
      setEngineFixture({...latest, upgrade_available: true, release: "previous"});
      await checkRelease();
      assert.equal(contents(result), "可安裝 " + tag);
      await install.onclick();
      assert.ok(install.disabled);
      assert.equal(install.classList.busy, true);
      assert.equal(install["aria-busy"], "true");
      assert.equal(contents(result), "");
      for (const [lang, button, stage] of [
        ["zh", "升级中…", "下载运行包 45%"], ["en", "Updating…", "Downloading runtime 45%"],
        ["tc", "升級中…", "下載執行套件 45%"],
      ]) {
        switchTo(lang);
        assert.equal(contents(install), button);
        assert.ok(contents(status).includes(stage));
      }
      assert.equal(find(status, "progress").attrs.value, 45);
      assert.equal(find(status, "progress").attrs.max, 100);
      assert.equal(pollDelay(), 1000);
      setEngineFixture({...latest, running: true, install_stage: "unpack"});
      await runScheduled();
      assert.ok(contents(status).includes("驗證並解壓縮執行套件…"));
      assert.equal(find(status, "progress").attrs.value, undefined);
      setEngineFixture({...latest, running: true, install_stage: "download_inputs",
        install_progress: {done: 18, total: 42}});
      await runScheduled();
      assert.ok(contents(status).includes("同步上游資料 18/42"));
      setEngineFixture({...latest, running: true, install_stage: "probe"});
      await runScheduled();
      assert.ok(contents(status).includes("執行啟動檢查…"));
      setEngineFixture(latest);
      await runScheduled();
      assert.equal(contents(result), "已更新至 " + version);
      assert.equal(install.classList.busy, false);
      assert.equal(install["aria-busy"], undefined);
      await checkLatest();
      for (const failed of [false, true]) {
        setEngineFixture({...latest, installed: false, started: false, release: null});
        await checkRelease();
        assert.equal(contents(result), "可安裝 " + tag);
        await install.onclick();
        assert.equal(contents(install), "部署中…");
        setEngineFixture(failed ? {...latest, installed: false, started: false, error: "fixture"} : latest);
        await runScheduled();
        assert.equal(contents(result), failed ? "" : "已部署 " + version);
      }
    } else if (scenario === "preview_stale_preference" || scenario === "preview_missing_preference") {
      const cached = scenario === "preview_stale_preference";
      assert.equal(await loadPanelLocale(), cached);
      assert.equal(locale, cached ? "en" : "zh");
      if (cached) assert.equal(panelPreference.card_language, "zh");
      else assert.equal(panelPreference, null);

      const image = $("pvImg"), retry = $("pvRetry");
      TH.cur = {};
      schedulePreview({immediate: true});
      await runScheduled();
      const englishPng = fixture.preview.png;
      assert.equal(image.src, englishPng);
      assert.equal(image.hidden, false);
      assert.equal(TH.renderedLang, "en");

      failPreview();
      schedulePreview({immediate: true});
      const pending = [image.src === englishPng, image.hidden];
      await runScheduled();
      assert.deepEqual([pending, [image.src === englishPng, image.hidden], retry.hidden],
        [[true, false], [true, false], false], scenario);
      assert.match(contents($("pvInfo")), /temporary preview failure/);
      assert.equal(TH.knownCardLang, "en");
      if (cached) assert.equal(panelPreference.card_language, "en");
      else assert.equal(panelPreference, null);
    } else {
      const image = $("pvImg"), retry = $("pvRetry");
      panelPreference = {language: "cn"};
      TH.cur = {};
      const cross = scenario === "preview_cross";
      const cases = cross ? [["zh", "zh", "tc"], ["zh", "zh", "zh"]] :
        [["en", "en"], ["zh", "zh"], ["tc", "tc"], ["tc", "en"]];
      for (const [panel, card, nextCard] of cases) {
        panelPreference.card_language = card;
        setCardLang(card);
        switchTo(panel);
        resetPreviewFailure();
        schedulePreview({immediate: true});
        await runScheduled();
        assert.deepEqual([image.src, image.hidden], [png, false], "preview success " + panel + "/" + card);
        failPreview();
        if (cross) {
          panelPreference.card_language = nextCard;
          switchTo("tc");
        }
        else schedulePreview({immediate: true});
        const pending = [image.src, image.hidden];
        await runScheduled();
        const display = cross ? [undefined, true] : [png, false];
        assert.deepEqual([pending, [image.src, image.hidden], retry.hidden], [display, display, false], panel + "/" + card);
        assert.match(contents($("pvInfo")), /temporary preview failure/);
      }
    }
    console.log("production DOM " + scenario + " PASS");
  };
  if (scenario) {
    operating().catch(error => { console.error(error); fail(); });
  } else {
  const matches = (source, wanted) => {
    assert.equal(source.length, Object.keys(wanted).length);
    assert.equal(new Set(source.map(row => row[0])).size, source.length);
    for (const [id, zh, en] of source) {
      assert.ok(Object.hasOwn(wanted, id), id);
      assert.equal(zh, wanted[id][0], id);
      assert.equal(en, wanted[id][1], id);
    }
  };
  matches(copy.words, expected.words);
  matches(copy.formats.map(([id]) => [id, catalog.get(id).zh, catalog.get(id).en]), expected.formats);
  assert.equal(Object.keys(copy.fields).length, modern ? 48 : 49);
  const fields = Object.entries(copy.fields).flatMap(([key, [label, hint]]) => [
    ["field." + key + ".label", label],
    ...(hint ? [["field." + key + ".hint", hint]] : []),
  ]);
  assert.equal(fields.length, Object.keys(expected.fields).length);
  for (const [id, en] of fields) assert.equal(en, expected.fields[id][1], id);
  for (const [id, [zh, en]] of Object.entries(expected.manual)) {
    if (["heading", "sync_hint", "save_error"].includes(id)) continue;
    assert.equal(catalog.get(id).zh, zh, id);
    assert.equal(catalog.get(id).en, en, id);
  }
  for (const [prefix, table] of [
    ["community.status.", Object.fromEntries(Object.entries(COMM).map(([key, [label]]) => [key, label]))],
    ["vision.route.", VTASK],
    ["vision.source.", VSOURCE],
  ]) {
    for (const [key, zh] of Object.entries(table)) {
      assert.equal(expected.dynamic[prefix + key][0], zh, prefix + key);
      assert.equal(expected.dynamic[prefix + key][1], legacyText(zh, "en"), prefix + key);
    }
  }
  dictionaries.tc = reviewed;
  const tokens = /\\{([a-z][a-z\\d_]*)\\}/g;
  const entries = Object.assign({}, ...Object.values(expected));
  assert.deepEqual(Object.keys(reviewed).sort(), Object.keys(entries).sort());
  const nodes = Object.entries(entries).map(([id, [zh, en]]) => {
    const args = Object.fromEntries([...en.matchAll(tokens)].map(([, key]) => [key, "__" + key + "__"]));
    const render = text => text.replace(tokens, (_, key) => args[key]);
    const node = localText(zh, en, id, args);
    return [id, node, { zh: render(zh), en: render(en), tc: render(reviewed[id]) }];
  });
  const dynamic = [
    [communitySnapshotText({name: "valence.json", label: "元素加成", result: "stale"}),
      "社群快照「元素效價」遠端仍是上一期"],
    [subscriptionSummaryText({total: 3, events: {"裂隙": 3}, event_names_en: {"裂隙": "Void Fissures"}}),
      "共 3 筆（虛空裂縫 3）"],
    [visionTaskText("riven", "explicit"), "工作：裂罅主讀 · 專用管道"],
  ];
  const attrs = new Map([
    ["data-i18n-placeholder", "vision.editor.placeholder"],
    ["data-i18n-aria-label", "vision.editor.label"],
  ]);
  const editor = {
    value: "保留原始提示詞 / keep this input",
    closest: () => null, matches: () => false,
    getAttribute: name => attrs.get(name) ?? null,
    setAttribute: (name, value) => attrs.set(name, value),
  };
  for (const lang of ["zh", "en", "tc", "en", "zh", "tc"]) {
    locale = lang;
    localeAttributes(editor);
    assert.equal(attrs.get("placeholder"), message("vision.editor.placeholder"));
    assert.equal(attrs.get("aria-label"), message("vision.editor.label"));
    assert.equal(editor.value, "保留原始提示詞 / keep this input");
    for (const [id, node, output] of nodes) {
      localeTextNode(node);
      assert.equal(node.data, output[lang], lang + " " + id);
    }
    for (const [node, tc] of dynamic) {
      localeTextNode(node);
      if (lang === "tc") assert.equal(node.data, tc);
      else assert.notEqual(node.data, tc);
    }
    assert.equal(legacyText("面板语言"), {zh: "面板语言", en: "Panel language", tc: "面板語言"}[lang]);
    assert.equal(legacyText("进度 1/5"), {zh: "进度 1/5", en: "Progress 1/5", tc: "進度 1／5"}[lang]);
  }
  console.log(processVersion + " " + nodes.length + " IDs, zh → en → tc → en → zh → tc");
  void (async () => {
    renderSubs({total: 1, events: {"裂隙": 1}, event_names_en: {"裂隙": "Void Fissures"},
      sessions: [{key: "fixture", umo: "fixture", push: null, subs: [{event: "裂隙", until: -1}]}]});
    await loadAbout();
    if (hasProjectLinks) {
      const collect = n => n?.tag === "input" ? [n] : (n?.children || []).flatMap(collect);
      const fields = collect($("projectLinks"));
      assert.ok(fields.every(node => node.attrs.readonly && node.attrs.type === "text"));
      assert.deepEqual(Array.from(fields, node => node.attrs.value), [
        "https://github.com/skyti1437/Warframe-SDJK-Assets/releases",
        "https://github.com/skyti1437/Warframe-SDJK-Bot/tree/bot-data",
        "https://github.com/skyti1437/warframe-damage-engine",
      ]);
    }
    engineTask({backend: "portable", platform: "windows-x86_64", port: 0, download_supported: true});
    assert.equal($("engineInstall").disabled, true);
    assert.equal($("engineCheck").disabled, true);
    for (const [lang, event, count, platform, status] of [
      ["tc", "虛空裂縫", "2 份（正常 2）", "支援 Linux x86_64 / arm64、macOS arm64 與 Windows x86_64", "本機引擎尚未安裝"],
      ["en", "Void Fissures", "2 files (Healthy 2)", "Supports Linux x86_64 / arm64, macOS arm64, and Windows x86_64", "The local engine is not installed"],
      ["zh", "裂隙", "2 份（正常 2）", "支持 Linux x86_64 / arm64、macOS arm64 和 Windows x86_64", "本机引擎未安装"],
      ["tc", "虛空裂縫", "2 份（正常 2）", "支援 Linux x86_64 / arm64、macOS arm64 與 Windows x86_64", "本機引擎尚未安裝"],
    ]) {
      locale = lang;
      assert.deepEqual([
        read(find($("subs"), "tbody").children[0].children[0], localeTextNode),
        read(find($("aboutData"), "td"), localeTextNode),
      ], [event, count]);
      assert.ok(read($("engineDownloadHint"), localeTextNode).startsWith(platform));
      assert.ok(read($("engineInstallState"), localeTextNode).startsWith(status));
      assert.match(read($("engineInstallState"), localeTextNode), /windows-x86_64/);
    }
    console.log("production renderSubs / loadAbout / engineTask DOM zh-Hant → en → zh-Hant");
  })().catch(error => { console.error(error); fail(); });
  }
`, {assert, modern, expected, reviewed, document, processVersion: process.version, console, el, $,
  hasProjectLinks: html.includes('id="projectLinks"'),
  unchanged, displayClock, state, fmtTime, armed, showErr, scenario, fixture, elements, png,
  bridge, read, clearTimeout, curView: scenario === "riven_modes" ? "vision" : "engine", Image: class { async decode() {} },
  FIELDS: {}, fieldRejections: new Map(), SAVEBAR: {}, scopeSaves: new Map(), visionAdv: false,
  scopeOf: () => "settings", scopeEdits: () => state.edits, curVal: key => state.edits[key],
  same: Object.is, vpBadge() {}, renderVisionRoutes() {}, renderRivenMode() {}, mgObserveEdits() {},
  VP: { cat: {customized: []} }, V_TASKS: { riven: [] }, curGroup: () => "riven", ids: values => values.join(", "),
  rawText: value => value,
  vpPut: (node, ...children) => node.replaceChildren(...children),
  findByClass: function findByClass(node, name) {
    if (node?.attrs?.class === name) return node;
    return node?.children?.map(child => findByClass(child, name)).find(Boolean);
  },
  setTimeout: (fn, ms) => { scheduled = fn; scheduledDelay = ms; }, runScheduled: () => scheduled(),
  pollDelay: () => scheduledDelay, setEngineFixture: value => { engineFixture = value; },
  resetPreviewFailure: () => { previewFailure = false; }, failPreview: () => { previewFailure = true; },
  setCardLang: lang => { cardLang = lang; },
  fail: () => { process.exitCode = 1; }});
"""

PANEL_RECOVERY_NODE = r"""
const assert = require("node:assert/strict");
const html = require("node:fs").readFileSync(0, "utf8");
function segment(start, end) {
  const offset = html.indexOf(start);
  const stop = html.indexOf(end, offset);
  assert.ok(offset >= 0 && stop > offset, start);
  return html.slice(offset, stop);
}
const nodes = new Map();
const $ = id => {
  if (!nodes.has(id)) nodes.set(id, {
    hidden: false, classList: {remove() {}},
    removeAttribute(key) { delete this[key]; },
    replaceChildren() {},
  });
  return nodes.get(id);
};
async function run() {
  await eval([
    segment("  function rememberCardLanguage(", "  const byConfig ="),
    segment("  async function loadPanelLocale(", "  class PanelLanguageError"),
    segment("  async function installLanguagePack(", '  window.addEventListener("focus"'),
  ].join("\n") + `
      let panelPreference = {language: ""}, panelLocaleLoading = false, savingLanguage = false;
      let locale = "zh", hasTC = false, ready = false, failRead = true, reads = 0, saves = [];
      let installingLanguage, packTimer;
      const item = {id: "tc", pack_id: "locale-tc", font_pack_id: "fonts-tc"};
      const panelLocale = $("panelLocale"), languageDialog = {open: true, close() { this.open = false; }};
      const installDialog = {open: false};
      const state = {}, TH = {}, message = key => key, showErr = () => {};
      const applyLocale = () => {}, applyChoices = () => { hasTC = true; };
      const byConfig = () => null, byId = id => hasTC ? {id} : null;
      const savePanelLocale = async (item, initial) => { saves.push([item.id, initial]); };
      const packIds = item => [item.pack_id, item.font_pack_id];
      const packReady = () => ready, packRunning = () => false, packFailed = () => false;
      const refreshLanguagePacks = async () => {};
      const packNotices = new Map(), paintLanguagePacks = () => {}, refreshLanguageViews = () => {};
      const updateLanguageControls = () => {}, restoreLanguageFocus = () => {};
      const bridge = {
        apiGet: async route => {
          assert.equal(route, "panel_language");
          reads++;
          if (failRead) { failRead = false; throw new Error("transient"); }
          return {language: ""};
        },
        apiPost: async route => {
          assert.equal(route, "asset_pack_install");
          ready = true;
        },
      };
    (async () => {
      await installLanguagePack(item, "initial");
      assert.deepEqual([reads, saves, languageDialog.open], [2, [["tc", true]], false]);
      console.log("transient panel_language GET recovered");
    })()
  `);
}
run().catch(error => { console.error(error); process.exitCode = 1; });
"""


def direct_tc_calls(path):
    """记录使用语言专用开关的作用域，忽略重排文件和行号漂移。"""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = {"uses_tc_pack"} | {
        node.asname
        for node in ast.walk(tree)
        if isinstance(node, ast.alias) and node.name == "uses_tc_pack" and node.asname
    }

    class Calls(ast.NodeVisitor):
        def __init__(self):
            self.scopes = []
            self.sites = []

        def visit_FunctionDef(self, node):
            self.scopes.append(node.name)
            self.generic_visit(node)
            self.scopes.pop()

        visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

        def visit_Call(self, node):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "uses_tc_pack") or (
                isinstance(func, ast.Name) and func.id in names
            ):
                self.sites.append(".".join(self.scopes) or "<module>")
            self.generic_visit(node)

    calls = Calls()
    calls.visit(tree)
    return sorted(calls.sites)


class LocaleBranchGuard(unittest.TestCase):
    def test_pending_language_preference_survives_subscription_round_trip(self):
        with i18n.use_registry(i18n.BUILTIN_REGISTRY):
            for alias in ("zh-Hant", "zh-TW", "繁體中文"):
                sub = Subscription.from_dict(
                    {"umo": "local", "platform": "pc", "event": "仲裁", "lang": alias}
                )
                self.assertEqual((sub.preferred_lang(), sub.to_dict()["lang"]), ("zh", "tc"))

    def test_business_tc_call_sites_match_reviewed_baseline(self):
        root = PAGE.parents[2]
        expected = {
            "main.py": (1, "dd8ceeb079a71d14"),
            "core/api_client.py": (8, "220362dd3f1e2783"),
            "core/commands/arbitration.py": (12, "2eac5cca7a292a4b"),
            "core/commands/daily.py": (2, "d5e21333a3f26b13"),
            "core/commands/directory.py": (1, "e418288faa3e4716"),
            "core/commands/dun.py": (7, "b0a0809a063189cf"),
            "core/commands/market.py": (10, "f253a0b36ad4fb85"),
            "core/commands/relic.py": (1, "8ab82833e9224687"),
            "core/commands/riven.py": (22, "e61824341c200c7c"),
            "core/commands/rotations.py": (
                4,
                "fa6c8114718ec936",
            ),  # _nm 并入共用的 rotation_item_name
            "core/commands/scan.py": (3, "b59db7f5913ac0a4"),
            "core/commands/trend.py": (1, "f47a3f59bc2d3b1e"),
            "core/commands/wiki_misc.py": (6, "5f52bb9a228c6489"),
            "core/damage_calc.py": (14, "f7f550a91f943d6e"),
            "core/damage_engine.py": (9, "4240891aec5a5a4f"),
            "core/de_worldstate.py": (37, "853614854c872117"),
            "core/drops.py": (2, "0492fa300f4f4486"),
            "core/formatters.py": (89, "37d59184b336dd8e"),  # 查询与推送共用同一个轮换武器名称分支
            "core/loadout_ocr.py": (20, "8e1e3aafa5cf6e30"),
            "core/messaging.py": (1, "0340de75289e5b34"),
            "core/parser.py": (1, "4cd767f9957e65fe"),
            "core/portable_riven.py": (12, "d7902dcff002b2bb"),
            "core/progenitor_replay.py": (1, "707d48504ae0f2d9"),
            "core/push.py": (
                16,
                "2638811ecbd6417c",
            ),  # 轮换与双衍切换各自只判断一次繁中分支
            "core/card_document.py": (3, "6f7341781ab4cbb5"),
            "core/card_fonts.py": (1, "a764d97904aae064"),
            "presentation/render.py": (11, "e9d62a0fe7573325"),
            "core/riven_analysis.py": (1, "0775f8dfecc7cbc8"),
            "core/riven_quotes.py": (1, "f7f75c1b15707ca6"),
            "core/riven_rating.py": (4, "b344c6772cf1b5bd"),
            "core/riven_sale.py": (1, "624fcae105326ba1"),
            "core/search.py": (1, "2419329067823cab"),
            "core/tents.py": (2, "22456b976ef8086e"),
            "core/ui_messages.py": (1, "cb6e9e2025b1cfa3"),
            "host/webpanel.py": (1, "b9ba0dd407237bf0"),
            "core/wiki_intro.py": (2, "2defee45f46af54e"),
        }
        from audit_domains import original_scope, scanned, unit

        if not MODERN:
            # 经典版另有原生画布，四个语言判断要独立复核。
            expected["ui_orokin/render.py"] = (4, "3c2229ae16ffc56b")
        grouped = {}
        for path in scanned(root):
            name = path.relative_to(root).as_posix()
            for scope in direct_tc_calls(path):
                grouped.setdefault(unit(name), []).append(original_scope(name, scope))
        actual = {}
        for name, scopes in grouped.items():
            digest = hashlib.sha256("\n".join(sorted(scopes)).encode()).hexdigest()[:16]
            actual[name] = (len(scopes), digest)
        self.assertEqual(actual, expected, "新增语言行为请使用消息键、语言目录或格式配置")


@unittest.skipUnless(ASSETS, "需要 SDJK_AUDIT_PACKS 指向离线真包")
class TCAssets(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = tempfile.TemporaryDirectory(prefix="sdjk-tc-test-")
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.cfg = {"asset_auto_download": False, "default_language": "tc"}
        self.manager = asset_packs.AssetPackManager(self.root, settings=lambda: self.cfg)
        self.addAsyncCleanup(self.manager.close)
        self.locales = i18n.LocaleProvider(self.manager)
        self.reg = await self.locales.request()
        self.renderer = render.ImageRenderer(self.root / "cards", asset_packs=self.manager)

    async def put(self, pack_id):
        with offline():
            return await import_pack(self.manager, Path(ASSETS), pack_id)

    async def test_installed_language_labels_follow_saved_option_order(self):
        await self.put("locale-tc")
        registry = await self.locales.request()
        field = WebPanel._effective_schema(registry)["default_language"]
        self.assertIn("tc", field["options"])
        self.assertEqual(
            field["labels"],
            [registry.specs[registry.configs[key]].native_name for key in field["options"]],
        )

    async def test_s2_community_worldstate_display_and_market_fallback(self):
        from core import api_client, formatters, loadout_ocr

        await self.put("locale-tc")
        registry = await self.locales.request()
        with i18n.use_registry(registry), i18n.use_lang("tc"):
            amount = "/Lotus/StoreItems/Types/PickUps/Credits/50000Credits"
            key = "/Lotus/Types/Challenges/Seasons/Daily/SeasonDailyAimGlide"
            de = de_worldstate._parse_nightwave({"ActiveChallenges": [{"Challenge": key}]})
            community = de_worldstate.community_nightwave(
                {
                    "activeChallenges": [
                        {
                            "id": "12SeasonDailyAimGlide",
                            "title": "Glider",
                            "description": "Kill 15 enemies",
                        },
                    ]
                }
            )
            a = de["activeChallenges"][0]
            b = community["activeChallenges"][0]
            for field in ("asset_id", "language_key", "parameters", "title", "desc", "standing"):
                self.assertEqual(a[field], b[field], field)
            self.assertIn("滑翔者", a["title"])
            self.assertIn("15", a["desc"])
            calendar = de_worldstate.community_calendar(
                {
                    "days": [
                        {
                            "date": "1999-01-01",
                            "events": [
                                {
                                    "type": "To Do",
                                    "challenge": {
                                        "title": "Starve The Beast",
                                        "description": "Destroy 75 Containers",
                                    },
                                },
                                {
                                    "type": "big prize!",
                                    "reward": "50,000 Credits",
                                    "uniqueName": amount,
                                },
                                {
                                    "type": "override",
                                    "upgrade": {
                                        "title": "A community override",
                                        "description": "Community text",
                                    },
                                },
                            ],
                        }
                    ]
                }
            )
            challenge, reward, unknown = calendar["days"][0]["events"]
            self.assertEqual((challenge["name"], challenge["count"]), ("餓死野獸", 75))
            self.assertEqual(reward["name"], "50,000 現金")
            self.assertEqual(
                (unknown["name"], unknown["desc_source"]), ("A community override", "community")
            )
            self.assertIn("A community override", calendar["noKey"])
            market_item = {"en": "Unmapped Market Item"}
            self.assertEqual(
                api_client._tc_wm_display(market_item)["names"]["zh-hant"], market_item["en"]
            )
            self.assertEqual(formatters._item_name(market_item), market_item["en"])
            project = de_worldstate._parse_construction({"ProjectPct": [0, 0, 7]})
            self.assertIn("項目 3", "\n".join(formatters.fmt_construction(project)[1]))
            self.assertIn("虛空風暴", parse_fissure_filter("void storm").describe())
            (reason,) = loadout_ocr._panel_conflict_reasons(
                {"total": "125", "damage_rows": [["总伤害", "250"]]}
            )
            self.assertIn("總傷害", loadout_ocr._quality_message(reason))

    async def test_command_catalog_and_slot_boundaries(self):
        from zipfile import ZipFile

        with ZipFile(Path(ASSETS) / TC_ARCHIVE) as archive:
            document = json.loads(archive.read("commands.json"))
        await self.put("locale-tc")
        registry = await self.locales.request()
        with i18n.use_registry(registry), i18n.use_lang("zh"):
            commands = i18n.tc_commands()
            self.assertEqual(set(commands), set(COMMAND_ALIASES))
            self.assertEqual(
                set(commands),
                set(plugin.WarframeSDJK._build_routes(object.__new__(plugin.WarframeSDJK))),
            )
            for route, command in commands.items():
                for example in command.examples:
                    result = parse(example)
                    self.assertEqual((result.command, result.lang), (route, None), example)
                    explicit = parse(example + " -tc")
                    self.assertEqual((explicit.command, explicit.lang), (route, "tc"), example)
            builtin = {
                command_word(word): route
                for word, route in (ALIAS_TO_COMMAND | EN_ALIAS_TO_COMMAND).items()
            }
            aliases = {}
            for route, command in commands.items():
                for alias in command.aliases:
                    word = command_word(alias)
                    self.assertNotIn(word, aliases)
                    aliases[word] = route
                    self.assertEqual(builtin.get(word, route), route, alias)
                    self.assertEqual(parse(alias).command, route, alias)
            self.assertEqual(len(aliases), 123)
            for query in ("娜塔喀薩", "娜塔咖薩"):
                self.assertEqual(parse(query).command, "natahgasa")
            self.assertEqual(parse("幫助").command, "help")
            self.assertEqual(parse("-tc 遺物 前紀 A1").content, ["前紀", "A1"])
            self.assertEqual(parse("遺物列表").preset_id, "list")
            self.assertEqual(
                parse_fissure_filter("鋼韌之道 捕獲 前紀").groups,
                [{"hard": True, "missions": {"capture"}, "tiers": {"Meso"}}],
            )
            parsed = parse('wm "Mesa Prime Set" 藍圖 -r -tc')
            query = parse_wm(parsed.content, quoted=parsed.quoted_content)
            self.assertEqual(
                (query.item, query.part_id, parsed.whisper), ("Mesa Prime Set", "blueprint", True)
            )
            quoted = parse('wm "藍圖" -tc')
            self.assertEqual(parse_wm(quoted.content, quoted=quoted.quoted_content).item, "藍圖")
        self.assertIsNone(parse("幫助").command)
        from core.parser import LEGACY_TC_OPTIONAL_ROUTES

        routes = document["routes"]
        self.assertEqual(set(routes), COMMAND_ALIASES.keys() - LEGACY_TC_OPTIONAL_ROUTES)
        for route in routes:
            broken = {**document, "routes": {k: v for k, v in routes.items() if k != route}}
            with self.subTest(route=route), self.assertRaisesRegex(ValueError, "missing"):
                validate_command_catalog(broken, allow_missing_routes=LEGACY_TC_OPTIONAL_ROUTES)
        unknown = {**document, "routes": {**routes, "unknown_route": routes["wm"]}}
        with self.assertRaisesRegex(ValueError, "unknown_route"):
            validate_command_catalog(unknown, allow_missing_routes=LEGACY_TC_OPTIONAL_ROUTES)
        document["routes"]["wm"]["aliases"].append("幫助")
        with self.assertRaisesRegex(ValueError, "conflicting alias"):
            validate_command_catalog(document, allow_missing_routes=LEGACY_TC_OPTIONAL_ROUTES)

    async def test_help_structure_coverage_and_admin_commands(self):
        from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host

        await self.put("locale-tc")
        await self.put("fonts-tc")
        registry = await self.locales.request()
        titles = [
            "最常用",
            "週期與日常",
            "週常輪替",
            "商店",
            "市場與裂罅",
            "遺物與資源",
            "傷害與配裝",
            "資料與推送",
        ]
        with offline(), i18n.use_registry(registry), i18n.use_lang("tc"):
            host = AuditHost(self.root, AuditRenderer(self.root / "help-cards", True))
            self.addAsyncCleanup(host.asset_packs.close)
            self.addAsyncCleanup(host.client._http.aclose)
            prepare_player_host(host)
            event = SimpleNamespace(
                unified_msg_origin="fixture:GroupMessage:help",
                get_group_id=lambda: "help",
                is_admin=lambda: True,
            )
            reply = await host._h_help(parse("幫助"), event, "pc")
            groups = {}
            notes = {"": []}
            section = ""
            for line in reply.lines:
                if line.startswith("◆ "):
                    section = line[2:]
                    groups[section] = []
                elif line.startswith("· "):
                    groups[section].append(line[2:].split("　", 1)[0])
                elif line.startswith("※ "):
                    notes.setdefault(section, []).append(line[2:])

            def routes(label):
                return {parse(part).command for part in label.split(" / ")}

            self.assertEqual(list(groups), titles)
            self.assertEqual(list(notes), ["", titles[-2], titles[-1]])
            self.assertEqual(tuple(map(len, notes.values())), (1, 5, 7))
            self.assertTrue(all("　" not in note for note in notes[titles[-2]]))
            mapped = set()
            for tc, zh, en in zip(
                groups.values(),
                plugin.HELP_TOPIC.values(),
                plugin.HELP_TOPIC_EN.values(),
                strict=True,
            ):
                for label, (zh_label, _), (en_label, _) in zip(tc, zh, en, strict=True):
                    with self.subTest(label=label):
                        self.assertEqual(routes(label), routes(zh_label))
                        self.assertEqual(routes(label), routes(en_label))
                        self.assertNotIn(None, routes(label))
                    mapped.update(routes(label))
            help_word, status_word = (
                part.split(" = ", 1)[0] for part in notes[titles[-1]][0].split("；")
            )
            self.assertEqual(mapped | routes(help_word) | routes(status_word), set(host._routes))
            other = SimpleNamespace(unified_msg_origin="fixture:GroupMessage:filtered-help")
            await host.groups.edit_option(
                other.unified_msg_origin, "disabled", lambda _: ["temporalarchimedea"]
            )
            for locale, topics, extra in (
                ("zh", plugin.HELP_TOPIC.values(), ("帮助", "状态")),
                ("en", plugin.HELP_TOPIC_EN.values(), ("wfhelp", "wfstatus")),
                (
                    "tc",
                    [[(label, "") for label in labels] for labels in groups.values()],
                    (help_word, status_word),
                ),
            ):
                with self.subTest(locale=locale), i18n.use_lang(locale):
                    labels = [*extra, *(label for rows in topics for label, _ in rows)]
                    reached = set().union(*(routes(label) for label in labels))
                    self.assertEqual(len(reached), 66)
                    for chat, temporal in ((event, True), (other, False)):
                        help_card = await host._h_help(parse("wfhelp"), chat, "pc")
                        listed = set().union(
                            *(
                                routes(line[2:].split("　", 1)[0])
                                for line in help_card.lines
                                if line.startswith("· ")
                            )
                        )
                        self.assertIn("deeparchimedea", listed)
                        self.assertEqual("temporalarchimedea" in listed, temporal)
                    self.assertEqual(reached, set(COMMAND_ALIASES), labels)
                    self.assertTrue(all(callable(host._routes[route]) for route in reached))
            for route, entry in i18n.localized_commands().items():
                for example in entry.examples:
                    with self.subTest(route=route, example=example):
                        self.assertEqual(parse(example).command, route)
                        self.assertTrue(callable(host._routes[route]))
            self.assertTrue(
                {
                    "裂罅拍賣 / 裂罅報價 武器名",
                    "wr 未開 [類別]",
                    "wiki / 百科 詞 / 翻譯 詞",
                    "融合 / 玄骸 / xh",
                }
                <= {label for labels in groups.values() for label in labels}
            )
            for suffix in ("-cn", "-en", "-tc"):
                self.assertNotIn(suffix, "\n".join(reply.lines))
            self.assertIn("（/help 屬系統內建指令）", reply.lines[0])
            self.assertIn("戰雄百夫長", notes[titles[-2]][0])
            self.assertIn("百夫長9999", notes[titles[-2]][1])
            renderer = host.renderer
            self.assertTrue(
                renderer.render(
                    reply.title, reply.lines, reply.footer, fonts=self.renderer.tc_fonts()
                )
            )
            page = renderer.pages[-1]
            self.assertEqual(page["kicker"], "COMMAND CODEX")
            self.assertTrue(page["layout"]["plain"])
            self.assertTrue(page["layout"]["table"])
            drawn = {row["value"]: row["color"] for row in page["texts"]}
            for word, color in zip(
                ("警報", "入侵", "限時活動", "武形秘儀"), renderer._HELP_CMD_COLORS, strict=True
            ):
                self.assertEqual(drawn[word], color, word)

            host.cfg["disabled_commands"] = ["sortie", "wr", "wiki", "xh"]
            for command in (
                ".預設平台 pc",
                ".開啟 推送",
                ".狀態",
                ".別名 添加 本群裂縫 虛空裂縫",
                ".早報 開啟 08:00",
                ".早報 關閉",
                ".禁用 虛空裂縫",
                ".禁用列表",
            ):
                with self.subTest(command=command):
                    self.assertIsNotNone(await host._handle_admin(event, command))
            filtered = await host._h_help(parse("幫助"), event, "pc")
            commands = i18n.tc_commands()
            self.assertIn("· 開核桃　" + commands["openrelic"].summary, filtered.lines)
            self.assertIn("· 執政官　" + commands["archon"].summary, filtered.lines)
            for label, route in (
                ("裂罅報價 武器名", "rm"),
                ("翻譯 詞", "translate"),
                ("融合", "valence"),
            ):
                self.assertIn(f"· {label}　" + commands[route].summary, filtered.lines)
            self.assertFalse(
                any(
                    line.startswith(("· 虛空裂縫", "· 突擊", "· wr ", "· wiki ", "· xh "))
                    for line in filtered.lines
                )
            )
            await host._handle_admin(event, ".啟用 虛空裂縫")
            await host._handle_admin(event, ".關閉 推送")
            await host._handle_admin(event, ".語言 tc")
            self.assertNotIn("fissures", host.groups.disabled_commands(event.unified_msg_origin))
            self.assertEqual(host.groups.lang(event.unified_msg_origin), "tc")

    async def test_admin_help_examples_route_and_apply_in_three_languages(self):
        from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host

        await self.put("locale-tc")
        registry = await self.locales.request()
        host = AuditHost(self.root, AuditRenderer(self.root / "admin-cards", False))
        self.addAsyncCleanup(host.asset_packs.close)
        self.addAsyncCleanup(host.client._http.aclose)
        prepare_player_host(host)
        host.locales = self.locales
        host.cfg["render_mode"] = "text"
        bad_replies = (
            "admin.alias_invalid",
            "admin.alias_usage",
            "admin.cmd_usage",
            "admin.group_only",
            "admin.permission_required",
            "admin.platform_usage",
            "admin.switch_usage",
            "digest.bad_time",
            "digest.enable_push_first",
            "digest.usage",
        )
        for locale, expected_aliases in (
            ("zh", {"裂隙查询": "fissures"}),
            ("en", {"fisshelp": "fissures"}),
            ("tc", {}),
        ):
            with offline(), i18n.use_registry(registry), i18n.use_lang(locale):
                host.cfg["default_language"] = "cn" if locale == "zh" else locale
                event = Event(platform="fixture")
                event.unified_msg_origin = f"fixture:GroupMessage:admin-{locale}"
                event.get_group_id = lambda: "admin-fixture"
                page = await host._h_help(parse("wfhelp"), event, "pc")
                notes = "\n".join(line for line in page.lines if line.startswith("※ "))
                examples = re.findall(r"(?<![\w/])\.[\w]+[^/（(;；。\n]*", notes)
                self.assertGreaterEqual(len(examples), 11)
                for example in examples:
                    command = example.strip()
                    # 帮助按功能分组。测试早报时满足其显式的推送前置条件。
                    if command.startswith((".digest", ".早报", ".早報")):
                        await host.groups.set_switch(event.unified_msg_origin, "推送", True)
                    with self.subTest(locale=locale, command=command):
                        event.message_str = command
                        event.stopped = False
                        with patch.object(host, "_handle_admin", wraps=host._handle_admin) as call:
                            results = [result async for result in host.on_message(event)]
                        self.assertTrue(event.stopped and results, command)
                        call.assert_awaited_once()
                        text = "\n".join(
                            segment.text
                            for result in results
                            for segment in result.chain
                            if isinstance(segment, Plain)
                        )
                        for key in bad_replies:
                            self.assertNotIn(i18n.format_ui(key), text)
                        if locale == "tc":
                            self.assertNotIn("fissures", text)
                group = host.groups.get(event.unified_msg_origin)
                self.assertIsNone(group["digest"]["time"])
                self.assertNotIn(
                    "fissures", host.groups.disabled_commands(event.unified_msg_origin)
                )
                aliases = host.groups.command_aliases(event.unified_msg_origin)
                self.assertEqual(aliases, expected_aliases)
                if locale == "tc":
                    self.assertNotRegex(
                        notes, r"\.(?:digest|alias|platform|enable|disable|language)\b"
                    )

    async def test_baro_forecast_arrival_valence_and_void_storm_replies(self):
        from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host

        from core import baro, formatters
        from core.push import decoded_rule

        await self.put("locale-tc")
        registry = await self.locales.request()
        host = AuditHost(self.root, AuditRenderer(self.root / "localized-cards", False))
        self.addAsyncCleanup(host.asset_packs.close)
        self.addAsyncCleanup(host.client._http.aclose)
        prepare_player_host(host)
        event = Event(platform="fixture")
        forecast = {
            "name": "Archon Stretch",
            "name_cn": "执刑官 延伸",
            "ducats": 300,
            "last": "2026-11-10",
            "silent": 2,
            "gap": 3,
            "score": 0.7,
        }
        with (
            offline(),
            i18n.use_registry(registry),
            patch.object(baro, "predict", return_value=[forecast]) as predict,
        ):
            for locale, command, item in (
                ("zh", "奸商 预测", "执刑官 延伸"),
                ("en", "baro predict", "Archon Stretch"),
                ("tc", "虛空商人 預測", "執政官 延伸"),
                ("tc", "虛商 預測", "執政官 延伸"),
            ):
                with self.subTest(command=command), i18n.use_lang(locale):
                    parsed = parse(command)
                    self.assertEqual(parsed.command, "voidtrader")
                    reply = await host._routes[parsed.command](parsed, event, "pc")
                    self.assertEqual(reply.title, i18n.format_ui("baro.predict_title_est"))
                    self.assertIn(item, "\n".join(reply.lines))
            self.assertEqual(predict.call_count, 4)
            with i18n.use_lang("tc"):
                stock = await host._h_voidtrader(parse("虛空商人"), event, "pc")
                self.assertIn("虛空商人 預測", "\n".join(stock.lines))
                self.assertNotIn("baro predict", "\n".join(stock.lines))
                now = datetime(2026, 11, 28, tzinfo=timezone.utc)
                activation = (now + timedelta(hours=6)).isoformat()
                with patch.object(formatters.display_time, "utc_now", return_value=now):
                    _, lines = formatters.fmt_timers([("虚空奸商", {"activation": activation})])
                self.assertIn("· 虛空商人　抵達　6 小時後抵達", lines)
                self.assertNotIn("0 分鐘", "\n".join(lines))
                tenet = await host._h_rotation_tenet(parse("教條武器"), event, "pc")
                self.assertRegex(tenet.lines[0], r"^◆ 元素效價更新：剩餘 [^（]+｜每 4 天一次$")
                self.assertIn("Ergo Glast", "\n".join(tenet.lines))
                await host.groups.set_switch(event.unified_msg_origin, "推送", True)
                for option in ("void storm", "虛空風暴"):
                    self.assertEqual(parse_fissure_filter(option).groups, [{"storm": True}])
                    reply = await host._h_dun(parse(f"訂閱 虛空裂縫 {option} 1小時"), event, "pc")
                    subs = host.subs.for_umo(event.unified_msg_origin)
                    self.assertEqual(len(subs), 1)
                    self.assertEqual(decoded_rule(subs[0])["branches"], [{"storm": True}])
                    status = await host._handle_admin(event, ".狀態")
                    for text in (
                        "\n".join(reply.lines),
                        "\n".join(status.lines),
                        PushDaemon._expire_text(subs),
                    ):
                        self.assertIn("虛空風暴", text)
                        self.assertNotIn("銳捷號", text)
                    await host.subs.remove(lambda sub: sub.sid == subs[0].sid)

    async def test_translation_collapses_identical_rows_only(self):
        await self.put("locale-tc")
        registry = await self.locales.request()
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        with i18n.use_registry(registry), i18n.use_lang("tc"):
            query = parse("翻譯 膛線 -w")
            result = await host._h_translate(query, None, "pc")
            self.assertEqual(result.raw_text, "[膛線] => Serration")
            pairs = [("膛線", "First"), ("膛線", "Second"), ("膛線", "First")]
            with patch.object(plugin, "locale_name_pairs", return_value=pairs):
                result = await host._h_translate(query, None, "pc")
                self.assertEqual(result.raw_text, "[膛線] => First\n[膛線] => Second")
            reverse = [("甲", "Serration"), ("甲", "Serration"), ("乙", "Serration")]
            with patch.object(plugin, "locale_name_pairs", return_value=reverse):
                result = await host._h_translate(parse("翻譯 Serration"), None, "pc")
                self.assertEqual(result.raw_text, "[Serration] => 甲\n[Serration] => 乙")

    async def test_bounty_subscription_filter_across_languages(self):
        from core.push import bounty_rule_hit, decoded_rule
        from core.store import GroupStore

        await self.put("locale-tc")
        registry = await self.locales.request()
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        host.groups = GroupStore(self.root / "groups.json", default_platform="pc")
        enable_fixture_push(host)
        host.subs = SubscriptionStore(self.root / "subscriptions.json")
        host.push = None
        event = Event(platform="fixture")
        umo = event.unified_msg_origin
        await host.groups.set_switch(umo, "推送", True)
        with i18n.use_registry(registry):
            with i18n.use_lang("tc"):
                await host._h_dun(parse("訂閱 賞金 扎日曼 高效殲滅"), event, "pc")
                await host._h_dun(parse("訂閱 賞金 實驗室 防禦"), event, "pc")
            with i18n.use_lang("en"):
                first, second = host.subs.for_umo(umo)
                rule = decoded_rule(first)
                self.assertEqual(rule["tags"], ["ZarimanSyndicate"])
                self.assertEqual(rule["tasks"], ["Exterminate"])
                path = "/Lotus/Types/Challenges/ZarimanExterminateFastComplete"
                self.assertTrue(bounty_rule_hit(rule, "ZarimanSyndicate", "", path))
                self.assertFalse(bounty_rule_hit(rule, "HexSyndicate", "", path))
                self.assertFalse(
                    bounty_rule_hit(rule, "ZarimanSyndicate", "", path.replace("FastComplete", ""))
                )
                self.assertEqual(decoded_rule(second)["tasks"], ["Defense"])
                await host._h_dun(
                    parse("subscribe cancel bounty Zariman efficient exterminate"), event, "pc"
                )
                self.assertEqual([s.sid for s in host.subs.for_umo(umo)], [second.sid])

    async def test_all_incarnon_evolutions_preserve_effect_numbers(self):
        from core.portable_riven import evolution_lines
        from core.riven_rating import display_names

        await self.put("locale-tc")
        registry = await self.locales.request()
        options = {
            path: rows
            for path, rows in display_names()["incarnon"].items()
            if isinstance(rows, dict)
        }
        self.assertEqual((len(options), sum(map(len, options.values()))), (98, 914))

        def numbers(text):
            return Counter(
                match.lstrip("+") for match in re.findall(r"[+\-]?\d+(?:,\d{3})*(?:\.\d+)?%?", text)
            )

        with i18n.use_registry(registry):
            for path, branches in options.items():
                weapon = {
                    "path": path,
                    "incarnon": [{"options": [{"id": code} for code in branches]}],
                }
                choices = {code: code for code in branches}
                for locale in ("en", "tc"):
                    with i18n.use_lang(locale):
                        lines = evolution_lines(weapon, choices)[1:]
                        self.assertEqual(len(lines), len(branches), path)
                        for line in lines:
                            name, effect = line.removeprefix("· ").split(" · ", 1)
                            code, _ = name.split(" ", 1)
                            with self.subTest(locale=locale, path=path, code=code):
                                if locale == "tc":
                                    self.assertNotIn("暫無效果說明", line)
                                    self.assertNotIn(i18n.format_ui("term.missing"), line)
                                    self.assertNotRegex(
                                        effect,
                                        r"[A-Za-z页奖关据显统时点轮数还项请该览仅应离获报内]",
                                    )
                                self.assertEqual(numbers(effect), numbers(branches[code][1]))

    async def test_cetus_cambion_phases_and_countdown(self):
        from datetime import datetime, timedelta, timezone

        from core import formatters

        await self.put("locale-tc")
        registry = await self.locales.request()
        now = datetime(2026, 9, 9, tzinfo=timezone.utc)
        with (
            i18n.use_registry(registry),
            i18n.use_lang("tc"),
            patch.object(formatters.display_time, "utc_now", return_value=now),
        ):
            for state, phase, seconds, expected in (
                ("fass", "Fass（白晝）", 1662, "剩餘 27 分鐘（27m 42s）"),
                ("vome", "Vome（夜晚）", 58, "剩餘 不到 1 分鐘（58s）"),
            ):
                expiry = (now + timedelta(seconds=seconds)).isoformat()
                _, lines = formatters.fmt_cetus(
                    {"_name": "cambion", "state": state, "expiry": expiry}
                )
                self.assertIn(f"· 魔裔禁地　{phase}　{expected}", lines)

    async def test_market_rank_routes_and_ducat_tiers(self):
        from core.commands.market import MarketCommands

        await self.put("locale-tc")
        market = MarketCommands()
        market.page_size = 12
        board = [{"ducats": value} for value in (15, 25, 45, 65, 100)]
        market.client = SimpleNamespace(ducats_board=AsyncMock(return_value=board))
        market._h_riven_rank = AsyncMock(return_value="DE")
        market._rank_guide = lambda _: "WM"
        market.client.RANK_CATEGORIES = MarketCommands._RANK_CN
        market.client.rank_rows = lambda: []
        with i18n.use_registry(await self.locales.request()):
            for locale, weekly, price in (
                ("zh", ("紫卡排行",), "排行 MOD"),
                ("en", ("rank riven", "rivenrank"), "rank mod"),
                ("tc", ("裂罅排行",), "排行 模組"),
            ):
                with self.subTest(locale=locale), i18n.use_lang(locale):
                    for command in weekly:
                        self.assertEqual(await market._h_rank(parse(command), None, "pc"), "DE")
                    self.assertEqual(await market._h_rank(parse(price), None, "pc"), "WM")
            for command, tier, values in (
                ("ducats gold", "金", [100]),
                ("ducats silver", "银", [45, 65]),
                ("ducats bronze", "铜", [15, 25]),
                ("primejunk 100", "金", [100]),
                ("junk 45", "银", [45, 65]),
                ("ducat 15", "铜", [15, 25]),
                ("杜卡德", "金", [100]),
                ("金垃圾", "金", [100]),
                ("銀垃圾", "银", [45, 65]),
                ("銅垃圾", "铜", [15, 25]),
                ("金部件比價", "金", [100]),
                ("銀部件比價", "银", [45, 65]),
                ("銅部件比價", "铜", [15, 25]),
            ):
                with (
                    self.subTest(command=command),
                    patch("core.formatters.fmt_ducat_junk", return_value=("tier", [])) as fmt_junk,
                ):
                    await market._h_ducats(parse(command), None, "pc")
                    selected, rows = fmt_junk.call_args.args
                    self.assertEqual((selected, [row["ducats"] for row in rows]), (tier, values))
            for alias, route in (("裂罅拍賣", "wr"), ("裂罅報價", "rm"), ("源裂罅報價", "rm")):
                self.assertEqual(parse(f"{alias} 絕路").command, route)
            for text in ("1999 日历 -cn", "1999 Calendar -en", "-tc 1999 日曆"):
                parsed = parse(text)
                self.assertEqual((parsed.command, parsed.content), ("calendar", []), text)
            self.assertEqual(parse("1999").command, "bounty")

    async def test_last_ducat_page_and_openrelic_filters(self):
        from core.commands.market import MarketCommands
        from core.commands.relic import RelicCommands
        from core import drops

        await self.put("locale-tc")
        market = MarketCommands()
        market.page_size = 10
        market.client = SimpleNamespace(
            ducats_board=AsyncMock(
                return_value=[
                    {"name": "Prime", "official_en": "Prime", "ducats": 100, "plat": 10, "dpp": 10}
                    for _ in range(22)
                ]
            )
        )
        owner = RelicCommands()
        owner.client = SimpleNamespace(fissures=AsyncMock(return_value=[]))
        owner._varzia_relic_keys = AsyncMock(return_value=set())
        owner._relic_cache = ({"Lith A1": {}}, {})
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            page = await market._h_ducats(parse("ducats gold -3"), None, "pc")
            self.assertEqual(
                [s.split("　")[0] for s in page.lines if s.startswith("· ")], ["· 21", "· 22"]
            )
            with patch.object(drops, "droppable_keys", return_value={"lith a1"}):
                for token in ("出庫", "未入庫"):
                    reply = await owner._h_openrelic(parse("開核桃 " + token), None, "pc")
                    self.assertIn("未入庫", reply.title)
                    owner._varzia_relic_keys.assert_awaited()

    async def test_tc_font_punctuation_width(self):
        await self.put("locale-tc")
        await self.put("fonts-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            font = self.renderer.locale_fonts().get("regular", render.FS_BODY)

            def width(text):
                return render._inline_width(render._measure_draw(), font, text) / render.SS

            title = "剩餘" + "！" * 18
            budget = width("剩餘！！")
            parts = self.renderer._wrap(title, font, budget)
            self.assertEqual("".join(parts), title)
            self.assertTrue(all(width(p) <= budget for p in parts))

    async def test_calendar_keeps_events_with_missing_dates_in_three_languages(self):
        await self.put("locale-tc")
        registry = await self.locales.request()
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        days = [
            {"date": date, "events": [{"type": "Big Prize!", "reward": "Kuva"}]}
            for date in (None, "1999-02-31", "1999-03-07")
        ]
        for locale, season, date in (
            ("zh", "春季", "03月07日"),
            ("en", "Spring", "Mar 07"),
            ("tc", "春季", "03月07日"),
        ):
            with self.subTest(locale=locale), i18n.use_registry(registry), i18n.use_lang(locale):
                data = de_worldstate.community_calendar({"season": "spring", "days": days})
                host.client = SimpleNamespace(calendar=AsyncMock(return_value=data))
                reply = await host._h_calendar(parse("calendar"), None, "pc")
                self.assertIn(season, reply.lines[0])
                self.assertNotIn("None", reply.lines[0])
                headings = [line.split("　") for line in reply.lines if "　" in line]
                self.assertEqual([heading[1] for heading in headings], ["—", "—", date])
                self.assertEqual(sum(line.startswith("· ") for line in reply.lines), 3)
                data["yearIteration"] = 0
                reply = await host._h_calendar(parse("calendar"), None, "pc")
                self.assertIn("0", reply.lines[0])

    async def test_frozen_riven_reference_drivers(self):
        from test_riven_rating import magistar_trait_reply
        from core import damage_calc, portable_riven

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            result = magistar_trait_reply()
            lines = portable_riven.live_trait_lines(result, "3+1-")
            self.assertTrue(
                any("近戰連打（5 級）" in line and "火焰 MOD ×2" in line for line in lines)
            )
            self.assertTrue(any("一階黃暴" in line for line in lines))
            self.assertTrue(any("首次持續傷害" in line for line in lines))
            result["build"]["arcanes"] = [
                {"path": "/Lotus/Upgrades/CosmeticEnhancers/Offensive/MeleeProcsSpread", "rank": 3}
            ]
            self.assertTrue(
                any(
                    "近戰濡染（3 級）" in line and "電擊觸發" in line
                    for line in portable_riven.live_trait_lines(result, "3+1-")
                )
            )
            for name, perk in (
                ("Felarx", "毀滅損耗"),
                ("Laetum", "制服損耗"),
                ("Phenmor", "制服損耗"),
            ):
                result["weapon"] = {"path": damage_calc.find_weapon_exact(name)["uniqueName"]}
                result["build"] = {"incarnonChoices": {"tier5": "5-1"}}
                lines = portable_riven.live_trait_lines(result, "3+1-")
                self.assertTrue(
                    any(perk in line and "50% 機率" in line and "2000%" in line for line in lines)
                )
                self.assertTrue(any("非暴擊命中越少" in line for line in lines))

    async def test_riven_weapon_class_labels_in_three_languages(self):
        from core import formatters, riven_analysis, riven_pools, riven_rating

        await self.put("locale-tc")
        names = {
            "zh": ("基伤", "近战伤害", "射速", "攻速", "伤害"),
            "en": ("Damage", "Melee Damage", "Fire Rate", "Attack Speed", "Damage"),
            "tc": ("傷害", "近戰傷害", "射速", "攻擊速度", "傷害"),
        }
        classes = {
            "rifle": "Rubico Prime",
            "pistol": "Lex Prime",
            "shotgun": "Boar Prime",
            "melee": "Orthos Prime",
            "archgun": "Larkspur Prime",
        }
        with i18n.use_registry(await self.locales.request()):
            for locale, (gun_dmg, melee_dmg, fire, attack, splice_gun_dmg) in names.items():
                with i18n.use_lang(locale):
                    for cls, weapon in classes.items():
                        with self.subTest(locale=locale, cls=cls):
                            melee = cls == "melee"
                            damage = melee_dmg if melee else gun_dmg
                            speed = attack if melee else fire
                            rates = ("melee_damage", "attack_speed" if not melee else "fire_rate")
                            _, lines = formatters.fmt_riven_analysis(
                                weapon, 1.2, cls, [(sid, 80) for sid in rates], []
                            )
                            for label in (damage, speed):
                                self.assertTrue(any(f"▲{label} +" in line for line in lines))
                            _, ranges = formatters.fmt_riven_ranges(
                                weapon, cls, (2, 0), list(rates), [], [], set()
                            )
                            self.assertIn(f'"{damage}"', "\n".join(ranges))
                            self.assertIn(f'"{speed}"', "\n".join(ranges))
                            recipes = riven_analysis.splice_recipes(cls, "melee_damage")
                            _, splice = formatters.fmt_riven_splice(recipes, cls=cls)
                            self.assertIn(
                                f"⟦w⟧{melee_dmg if melee else splice_gun_dmg}⟦/w⟧",
                                "\n".join(splice),
                            )
                            if melee:
                                self.assertIn(f"⟦w⟧{speed}⟦/w⟧", "\n".join(splice))
                            self.assertEqual(
                                riven_rating.stat_label("damage", melee, full=True), damage
                            )
                            self.assertEqual(
                                riven_rating.stat_label(rates[1], melee, full=True), speed
                            )
                            stats = []
                            for sid in ("status_chance", "crit_chance"):
                                lo, hi = riven_analysis.stat_range(sid, cls, 1.2, 2, 0)
                                stats.append((sid, (lo + hi) / 2))
                            preview = riven_analysis.splice_preview(
                                stats, [], cls, 1.2, pool=riven_pools.class_pool(cls)
                            )
                            _, analysis = formatters.fmt_riven_analysis(
                                weapon, 1.2, cls, stats, [], splice=preview
                            )
                            note = "\n".join(analysis)
                            if locale == "en":
                                self.assertIn(f"Missing {damage} (", note)
                                if not melee:
                                    self.assertNotIn("Missing Melee Damage", note)

    async def test_s3_currency_and_countdown_formats(self):
        from datetime import datetime, timedelta, timezone

        from core import formatters as fmt

        await self.put("locale-tc")
        registry = await self.locales.request()
        now = datetime(2026, 9, 9, tzinfo=timezone.utc)
        expectations = {
            "zh": (
                "300杜",
                "300 杜卡德",
                "12万现金",
                "120,000 现金",
                "6小时0分",
                "1h 1m",
                "已结束",
            ),
            "en": (
                "300 Ducats",
                "300 Ducats",
                "120k Credits",
                "120,000 Credits",
                "6h",
                "1h 1m 1s",
                "Ended",
            ),
            "tc": (
                "300 杜卡德",
                "300 Orokin 杜卡德金幣",
                "12 萬現金",
                "120,000 現金",
                "6 小時",
                "1h 1m 1s",
                "已結束",
            ),
        }
        with (
            i18n.use_registry(registry),
            patch.object(fmt.display_time, "utc_now", return_value=now),
        ):
            for locale, (
                ducats,
                full_ducats,
                credits,
                full_credits,
                body,
                precise,
                ended,
            ) in expectations.items():
                with self.subTest(locale=locale), i18n.use_lang(locale):
                    expected = {
                        "zh": ["1万现金", "2.5万现金"],
                        "tc": ["1萬現金", "2.5萬現金"],
                        "en": ["10K cr", "25K cr"],
                    }
                    self.assertEqual(
                        [fmt.alert_reward_labels({"credits": n})[0] for n in (10000, 25000)],
                        expected[locale],
                    )
                    if locale == "tc":
                        path = "/Lotus/StoreItems/Types/Recipes/WarframeRecipes/SentientBlueprint"
                        self.assertEqual(
                            de_worldstate.tc_alert_rewards({"items": [path]}), ["Caliban 藍圖"]
                        )
                    for key, labels in {
                        "TauNode102": ("熔城溺亡党", "Fornax Drowners", "焚市沉溺幫"),
                        "TauNode151": ("污沼派达扎纳", "Sump Dazannah", "合污流達贊納"),
                        "SolNode851": ("炽蛇军", "Scaldra", "清剿隊"),
                        "SolNode850": ("科腐者", "Techrot", "科腐者"),
                    }.items():
                        row = de_worldstate._parse_fissures({"ActiveMissions": [{"Node": key}]})[0]
                        self.assertEqual(
                            fmt._fissure_faction(row), labels[("zh", "en", "tc").index(locale)]
                        )
                    self.assertEqual(fmt.format_currency("ducats", 300, "compact"), ducats)
                    self.assertEqual(fmt.format_currency("ducats", 300), full_ducats)
                    self.assertEqual(fmt.format_currency("credits", 120000, "compact"), credits)
                    self.assertEqual(fmt.format_currency("credits", 120000), full_credits)
                    self.assertEqual(de_worldstate.credits_text(120000), full_credits)
                    self.assertEqual(fmt.format_countdown(21600.9), body)
                    for seconds in (0, -0.1, -3600):
                        self.assertEqual(fmt.format_countdown(seconds), ended)
                        self.assertEqual(fmt.format_countdown(seconds, "seconds"), ended)
                    self.assertEqual(de_worldstate._fmt_left(3661900), "1h 1m")
                    expiry = (now + timedelta(seconds=3661.9)).isoformat()
                    self.assertEqual(fmt._left_pair(expiry), (fmt.countdown(expiry), precise))
                    self.assertEqual(fmt._left_pair(now.isoformat()), (ended, ""))
                    self.assertEqual(fmt.countdown(""), "?")
            with i18n.use_lang("tc"):
                self.assertEqual(fmt.format_countdown(21659.9, "compact"), "6時")
                self.assertEqual(fmt.format_countdown(21660, "compact"), "6時 1分")
                self.assertEqual(fmt.format_countdown(60, "compact"), "1分")
                self.assertEqual(fmt.format_countdown(59.9), "不到 1 分鐘")
                self.assertEqual(fmt.format_countdown(86400), "1 天")

    async def test_help_damage_option_examples(self):
        from core import damage_calc

        await self.put("locale-tc")
        registry = await self.locales.request()
        examples = {
            "應感": ("form", "incarnon"),
            "次要開火": ("form", "alt_fire"),
            "空中": ("deployment", "archwing"),
            "滿層": ("galv_stacks", -1),
            "鋼韌": ("steel_path", True),
            "赤毒輻射60": ("lich_bonus", {"element": "radiation", "pct": 60}),
        }
        with i18n.use_registry(registry), i18n.use_lang("tc"):
            for route in ("damage", "scandamage"):
                for option, (key, value) in examples.items():
                    with self.subTest(route=route, option=option):
                        spec, weapon = damage_calc.parse_args(["卡拉克", option], route=route)
                        self.assertEqual(weapon, ["卡拉克"])
                        self.assertEqual(spec[key], value)

    async def test_equipment_aliases(self):
        from unittest.mock import AsyncMock

        from core import damage_calc, drops, search
        from core.api_client import WarframeClient
        from core.commands.relic import _farm_resolve
        from core.game_terms import tc_query_english
        from core.parser import _STAT_LOOKUP

        await self.put("locale-tc")
        registry = await self.locales.request()
        host = object.__new__(plugin.WarframeSDJK)
        host.cfg = {"disabled_commands": []}
        client = object.__new__(WarframeClient)
        client._aliases = {}
        host.client = client
        primes = {
            "絕路 Prime": "Rubico Prime",
            "絕路P": "Rubico Prime",
            "絕路 P": "Rubico Prime",
            "犀牛P": "Rhino Prime",
            "牛P": "Rhino Prime",
            "槍女P": "Mesa Prime",
            "女槍P": "Mesa Prime",
            "守望者P": "Vectis Prime",
            "聖裝絕路": "Rubico Prime",
            "聖裝犀牛": "Rhino Prime",
        }
        lich = {
            "赤毒 布拉瑪": ("Kuva Bramma", "kuva_bramma"),
            "教條 循環離子槍": ("Tenet Cycron", "tenet_cycron"),
            "勾瘩 血肢": ("Coda Hema", "coda_hema"),
        }
        names = {
            "咖哩": "Excalibur",
            "咖哩棒": "Excalibur",
            "聖劍": "Excalibur",
            "黑咖哩": "Excalibur Umbra",
            "大牛": "Rhino",
            "電男": "Volt",
            "磁力妹": "Mag",
            "冰男": "Frost",
            "奶媽": "Trinity",
            "T媽": "Trinity",
            "奶爸": "Oberon",
            "毒媽": "Saryn",
            "音媽": "Banshee",
            "女妖": "Banshee",
            "死靈": "Nekros",
            "摸屍": "Nekros",
            "水男": "Hydroid",
            "鳥姐": "Zephyr",
            "大聖": "Wukong",
            "龍甲": "Chroma",
            "女武神": "Valkyr",
            "加速娃": "Nova",
            "減速娃": "Nova",
            "哪吒": "Nezha",
            "胖子": "Grendel",
            "貓甲": "Khora",
            "花甲": "Wisp",
            "火雞": "Ember",
            "膛線": "Serration",
            "暴風使者": "Stormbringer",
            "充沛": "Arcane Energize",
            "盲怒": "Blind Rage",
            "馬鈴薯": "Orokin Catalyst",
            "福馬": "Forma",
            "杜卡": "Orokin Ducats",
            "開核桃": "Void Relic",
            "夜靈": "Plains of Eidolon",
            "裂罅": "Riven Mods",
        }
        market_items = [
            {"en": f"{name} Set", "url_name": f"{name.lower().replace(' ', '_')}_set"}
            for name in sorted(set(primes.values()))
        ]
        market_items.append({"en": "Arcane Energize", "url_name": "arcane_energize"})
        client.wm_items = AsyncMock(return_value=market_items)
        dispositions = json.loads((DATA / "dispositions_rivenmirror.json").read_bytes())
        client.wm_riven_weapons = AsyncMock(
            return_value=[{"en": name, **row} for name, row in dispositions["entries"].items()]
        )
        with offline(), i18n.use_registry(registry), i18n.use_lang("tc"):
            for query, english in {**names, **primes}.items():
                with self.subTest(query=query):
                    self.assertEqual(tc_query_english(query), english)
                    self.assertEqual(search.best(query)["en"], english)
                    self.assertEqual(search.best(query)["score"], 0)
            _, rewards = drops.relic_identity_view()
            for query, english in primes.items():
                with self.subTest(query=query):
                    parsed = parse(f'查價 "{query}" 藍圖 -r')
                    wm = parse_wm(parsed.content, quoted=parsed.quoted_content)
                    self.assertEqual(
                        (wm.item, wm.part_id, parsed.whisper), (query, "blueprint", True)
                    )
                    item = await client.resolve_wm_item(wm.item)
                    self.assertEqual(item["en"], f"{english} Set")
                    plan = _farm_resolve(f"{query} 藍圖", rewards, {})
                    self.assertEqual(len(plan[1]), 1)
                    self.assertEqual(plan[2], "")
                    if english in ("Rubico Prime", "Vectis Prime"):
                        self.assertEqual(damage_calc.find_weapon_exact(query)["name"], english)
                        self.assertEqual((await client.resolve_riven_weapon(query))["en"], english)
            for name, (english, slug) in lich.items():
                for query in (name, name.replace(" ", "")):
                    with self.subTest(query=query):
                        self.assertEqual(search.best(query)["en"], english)
                        self.assertEqual(damage_calc.find_weapon_exact(query)["name"], english)
                        self.assertEqual(client.resolve_lich_weapon(query, fuzzy=False), slug)
                        self.assertEqual((await client.resolve_riven_weapon(query))["en"], english)
            self.assertEqual(damage_calc.find_mod_exact("暴風使者")["name"], "Stormbringer")
            self.assertEqual((await client.resolve_wm_item("充沛"))["en"], "Arcane Energize")
            self.assertEqual(drops.relic_reward_lookup("絕路 Prime 槍管"), "绝路 Prime 枪管")
            self.assertEqual(
                _farm_resolve("絕路P 槍管", rewards, {}),
                ("绝路 Prime", ["绝路 Prime 枪管"], ""),
            )
            for query, suffix in (
                ("黑咖哩", "Excalibur_Umbra"),
                ("槍女P", "Mesa_Prime"),
                ("充沛", "Arcane_Energize"),
                ("裂罅", "Riven_Mods"),
            ):
                reply = await host._h_wiki(parse(f"百科 {query}"), None, "pc")
                self.assertIn(
                    f"https://wiki.warframe.com/w/{suffix}", reply.extra_text or reply.raw_text
                )
            for example, positive, negative in (
                (
                    "絕路P 暴率225 暴傷178 -變焦36",
                    [("crit_chance", 225), ("crit_damage", 178)],
                    [("zoom", 36)],
                ),
                (
                    "絕路 Prime 多射120 基傷200 -裝填30",
                    [("multishot", 120), ("melee_damage", 200)],
                    [("reload_speed", 30)],
                ),
            ):
                typed = host._riven_text_input(parse(f"裂罅分析 {example}"))
                self.assertEqual(
                    (typed.weapon, typed.positive, typed.negative),
                    ("Rubico Prime", positive, negative),
                )
        for stat, words in {
            "crit_chance": "暴擊機率",
            "crit_damage": "暴傷 爆傷 暴擊傷害",
            "status_chance": "觸發 觸發機率 觸率",
            "melee_damage": "基傷 傷害",
            "multishot": "多重射擊 多射",
            "reload_speed": "裝填 裝填速度",
            "magazine_capacity": "彈匣 彈匣容量",
            "zoom": "變焦",
            "fire_rate": "射速",
            "attack_speed": "攻速",
            "slide_crit": "滑暴 滑行暴擊",
            "range": "範圍 攻擊範圍",
            "initial_combo": "連擊 初始連擊",
            "combo_duration": "連擊持續時間",
            "punch_through": "穿透",
            "recoil": "後座力 武器後座力",
            "projectile_speed": "飛行速度 投射物速度",
            "heat_damage": "火焰",
            "cold_damage": "冰凍",
            "electric_damage": "電擊",
            "toxin_damage": "毒素",
            "impact_damage": "衝擊",
            "puncture_damage": "穿刺",
            "slash_damage": "切割",
        }.items():
            for word in words.split():
                self.assertEqual(_STAT_LOOKUP[word], stat, word)

    async def test_expiry_groups_each_effective_language_and_deduplicates_mentions(self):
        from logging import getLogger

        await self.put("locale-tc")
        registry = await self.locales.request()
        store = SubscriptionStore(self.root / "expiry-test.json")
        delivered = []

        async def send(umo, text, at):
            delivered.append((umo, text, at))

        umo = "fixture:GroupMessage:l10n"
        daemon = PushDaemon(None, store, send, getLogger(__name__))
        with i18n.use_registry(registry):
            for locale, sid, owner in (
                ("zh", "sc-1", "fixture-a"),
                ("tc", "tc-1", "fixture-b"),
                ("en", "en-1", "fixture-a"),
                ("tc", "tc-2", "fixture-b"),
            ):
                await store.add(
                    Subscription(
                        umo,
                        "pc",
                        "裂隙",
                        rule="steel capture",
                        until=99,
                        lang=locale,
                        sid=sid,
                        created_by=owner,
                    )
                )
            await daemon._expire_sweep(100)
            await daemon._expire_sweep(101)
        self.assertEqual(len(delivered), 1)
        target, text, mentions = delivered[0]
        self.assertEqual(target, umo)
        self.assertEqual(mentions, ["fixture-a", "fixture-b"])
        zh, tc, en = text.split("\n\n")
        self.assertIn("#sc-1", zh)
        self.assertIn("鋼韌之道 捕獲", tc)
        self.assertIn("#tc-1", tc)
        self.assertIn("#tc-2", tc)
        self.assertIn("#en-1", en)
        self.assertNotIn("#en-1", tc)
        self.assertFalse(store.all())

    async def test_regular_push_fields_survive_mixed_language_retry(self):
        from datetime import datetime, timezone
        from logging import getLogger

        from test_card_locale_audit import STAMP, observe_terms, tc_field_findings

        from core import formatters
        from scripts.build_tc_locale import _read_sources

        await self.put("locale-tc")
        registry = await self.locales.request()
        root = PAGE.parents[2]
        source_override = os.environ.get("SDJK_TC_SOURCE")
        frozen_terms = None
        # 开源包使用正式资产验证推送，私有构建额外对照冻结词源。
        if source_override or (root / "dist/package_release.py").is_file():
            source = (
                Path(source_override) if source_override else root / "kb_src/asset-packs/locale-tc"
            )
            frozen_terms = _read_sources(source)[:3]
        now = datetime.fromtimestamp(STAMP, timezone.utc)
        start = int(now.timestamp())
        expiry = de_worldstate._iso((start + 1800) * 1000)
        live = False
        reward_path = "/Lotus/Types/Items/MiscItems/Kuva"
        challenge = next(
            key
            for key, row in de_worldstate._load_file("challenges_en.json").items()
            if "Entrati" in key and row.get("name") and "|COUNT|" not in row.get("desc", "")
        )

        async def fissures(_platform):
            row = {
                "nodeKey": "SolNode94",
                "node": de_worldstate._node_name("SolNode94"),
                "missionCode": "MT_SURVIVAL",
                "missionType": "Survival",
                "tier": "Meso",
                "isHard": True,
                "expiry": expiry,
            }
            return [dict(row, id=key) for key in (("existing", "fresh") if live else ("existing",))]

        async def bounty_cycle():
            return {
                "expiry": (start + (3600 if live else 1800)) * 1000,
                "bounties": {
                    "EntratiLabSyndicate": [{"node": "SolNode94", "challenge": challenge}]
                },
            }

        async def arbitration(_client):
            key = "SolNode94" if live else "SolNode74"
            return {
                "key": key,
                "line": "Carme（木星） · 生存",
                "mission": "Survival",
                "tier": "A",
                "low_sample": True,
                "start": start,
                "end": start + 1800,
            }

        async def alerts(_platform):
            row = {
                "node": de_worldstate._node_name("SolNode74"),
                "type": de_worldstate.mission_type("MT_RESCUE"),
                "min_level": 15,
                "max_level": 25,
                "reward": {"items": [reward_path], "counts": [2], "credits": 12000},
            }
            return [{"id": "fresh" if live else "existing", "active": True, "mission": row}]

        async def invasions(_platform):
            return [
                {
                    "id": "fresh" if live else "existing",
                    "node": de_worldstate._node_name("SolNode74"),
                    "attacker": {"faction": de_worldstate.faction_name("FC_INFESTATION")},
                    "defender": {"faction": de_worldstate.faction_name("FC_CORPUS")},
                }
            ]

        async def trader(_platform):
            return {
                "active": live,
                "location": de_worldstate._node_name("SolNode74"),
                "activation": expiry,
                "expiry": expiry,
            }

        client = SimpleNamespace(
            fissures=fissures,
            bounty_cycle=bounty_cycle,
            alerts=alerts,
            invasions=invasions,
            void_trader=trader,
        )
        checks = {
            "裂隙": ("新裂縫", "新裂隙", "New Fissure", ("[前紀]", "生存", "鋼韌之道", "30 分鐘")),
            "赏金": ("新賞金", "新赏金", "New bounty", ("解剖聖堂",)),
            "仲裁": (
                "已輪替",
                "仲裁已轮换",
                "Arbitration rotated",
                ("仲裁", "評級 A", "樣本數少", "30 分鐘", "評分範圍"),
            ),
            "警报": (
                "新警報",
                "新警报",
                "New Alert",
                ("救援", "等級 15–25", "赤毒 ×2", "1.2萬現金"),
            ),
            "入侵": ("新入侵", "新入侵", "New Invasion", (" 對 ",)),
            "奸商": ("已抵達", "奸商已抵达", "has arrived", ("已抵達", "30 分鐘", "後離開")),
        }
        with (
            i18n.use_registry(registry),
            patch("core.push.time.time", return_value=start),
            patch.object(formatters.display_time, "utc_now", return_value=now),
            patch("core.push.arbi.current", side_effect=arbitration),
            patch("core.push.arbi.fetch_tables", side_effect=ValueError("offline fixture")),
        ):
            for index, (kind, (tc_title, zh_title, en_title, fields)) in enumerate(checks.items()):
                with self.subTest(kind=kind):
                    store_path = self.root / f"mixed-subs-{index}.json"
                    state_path = self.root / f"mixed-state-{index}.json"
                    store = SubscriptionStore(store_path)
                    delivered = []
                    terms = []

                    async def send(umo, text, at):
                        delivered.append((umo, text, at))
                        if len(delivered) == 1:
                            raise TimeoutError("trigger persisted retry")

                    for language, owner in (
                        ("zh", "fixture-a"),
                        ("en", "fixture-b"),
                        ("tc", "fixture-b"),
                    ):
                        await store.add(
                            Subscription(
                                "fixture",
                                "pc",
                                kind,
                                lang=language,
                                created_by=owner,
                            )
                        )
                    daemon = PushDaemon(
                        client, store, send, getLogger(__name__), state_path=state_path
                    )
                    live = False
                    await daemon.tick()
                    self.assertEqual(delivered, [])
                    live = True
                    with observe_terms(terms):
                        await daemon.tick()
                    self.assertEqual(len(delivered), 1)
                    pending = daemon._pending[0]
                    sections = {
                        section["locale"]: section["text"] for section in pending["sections"]
                    }
                    self.assertEqual(set(sections), {"zh", "en", "tc"})
                    self.assertIn(zh_title, sections["zh"])
                    self.assertIn(en_title, sections["en"])
                    self.assertIn(tc_title, sections["tc"])
                    for value in fields:
                        self.assertIn(value, sections["tc"])
                    if frozen_terms is not None:
                        report = {
                            "route": "push",
                            "title": "",
                            "footer": "",
                            "lines": sections["tc"].splitlines(),
                            "text": [],
                            "actions": [],
                            "pages": [],
                            "terms": terms,
                        }
                        self.assertEqual(tc_field_findings(report, frozen_terms, []), [])
                    other = PushDaemon(
                        client,
                        SubscriptionStore(store_path),
                        send,
                        getLogger(__name__),
                        state_path=state_path,
                    )
                    await other.tick()
                    await other.tick()
                    self.assertEqual(len(delivered), 2)
                    self.assertEqual(delivered[0], delivered[1])
                    self.assertCountEqual(delivered[1][2], ["fixture-a", "fixture-b"])
                    self.assertFalse(other._pending)

    async def test_wiki_intro_switch_karak_in_zh_and_tc(self):
        from unittest.mock import AsyncMock

        from core.api_client import WarframeClient

        await self.put("locale-tc")
        await self.put("wiki-intro")
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        host.asset_packs = self.manager
        host.client = WarframeClient()
        self.addAsyncCleanup(host.client.close)
        host.client.resolve_wm_item = AsyncMock(return_value=None)
        registry = await self.locales.request()
        link = "https://wiki.warframe.com/w/Karak"
        for lang in ("zh", "tc"):
            for enabled in (False, True):
                with self.subTest(lang=lang, wiki_intro=enabled):
                    host.cfg = {"wiki_intro": enabled}
                    with i18n.use_registry(registry), i18n.use_lang(lang), offline():
                        reply = await host._h_wiki(parse("wiki Karak"), None, "pc")
                        if enabled:
                            self.assertTrue(reply.title and reply.lines)
                            self.assertFalse(reply.raw_text or reply.text_only)
                            self.assertIn(link, reply.extra_text)
                        else:
                            results = [
                                result
                                async for result in host._build_content_results(
                                    Event(),
                                    reply,
                                    parse("wiki Karak"),
                                    image_options=(False, None, None),
                                )
                            ]
                            self.assertTrue(reply.raw_text or reply.text_only)
                            self.assertFalse(reply.extra_text)
                            self.assertEqual(len(results), 1)
                            self.assertTrue(
                                all(isinstance(item, Plain) for item in results[0].chain)
                            )
                            self.assertEqual(
                                [
                                    line
                                    for line in results[0].chain[0].text.splitlines()
                                    if link in line
                                ],
                                [reply.raw_text if lang == "tc" else link],
                            )
                            if lang == "tc":
                                self.assertEqual(results[0].chain[0].text, reply.raw_text)
                                self.assertFalse(reply.title or reply.lines)
                            else:
                                self.assertEqual(reply.title, "wiki 直达")
                                self.assertEqual(reply.lines[1], link)

    async def test_wiki_exact_identity_across_display_languages(self):
        from core import wiki_intro
        from core.api_client import WarframeClient

        await self.put("locale-tc")
        registry = await self.locales.request()
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        host.asset_packs = self.manager
        host.cfg = {"wiki_intro": True}
        host.client = WarframeClient()
        self.addAsyncCleanup(host.client.close)
        host.client.resolve_wm_item = AsyncMock(return_value=None)
        for installed in (False, True):
            if installed:
                await self.put("wiki-intro")
            for lang, query, title, page in (
                ("en", "膛線", "Serration", "Serration"),
                ("en", "絕路P", "Rubico Prime", "Rubico_Prime"),
                ("zh", "馬鈴薯", "奥罗金催化剂", "Orokin_Catalyst"),
                ("tc", "Requiem IV", "IV", "Requiem_IV_Relic"),
                ("tc", "前紀 V11 遺物", "V11", "Meso_V11_Relic"),
                ("tc", "1,500 credits cache", "1,500", "1,500_Credits_Cache"),
                ("tc", "Arbitration", "仲裁", "Arbitration"),
                ("tc", "Void Fissure", "虛空裂縫", "Void_Fissure"),
            ):
                with (
                    self.subTest(installed=installed, lang=lang, query=query),
                    offline(),
                    i18n.use_registry(registry),
                    i18n.use_lang(lang),
                ):
                    reply = await host._h_wiki(parse("wiki " + query), None, "pc")
                    self.assertIn(title, reply.title)
                    self.assertIn("/w/" + page, reply.extra_text)
                    self.assertTrue(reply.lines)
                    if page.endswith("_Relic"):
                        self.assertIn(i18n.format_ui("wiki.relic_rewards_head"), reply.lines)
                        self.assertTrue(
                            any(i18n.format_ui("relic.rarity_rare") in line for line in reply.lines)
                        )
            with i18n.use_registry(registry), i18n.use_lang("tc"):
                _, origins = wiki_intro._relic_part_card("Redeemer Prime Blade", limit=1)
                self.assertIn("古紀 D5", origins[2])
                self.assertIn(i18n.format_ui("relic.rarity_common"), origins[2])
        host.client.resolve_wm_item.assert_not_awaited()

    async def test_index_and_semantic_snapshots(self):
        self.assertEqual(list(self.reg.configs), ["cn", "en"])
        self.assertTrue(parse("fissures -tc").needs_tc_locale)
        self.assertEqual(parse("-tc fissures").command, "fissures")
        await self.put("locale-tc")
        new = await self.locales.request()
        self.assertIsNot(new, self.reg)
        self.assertEqual(list(new.configs), ["cn", "en", "tc"])
        with i18n.use_registry(new), i18n.use_lang("tc"):
            self.assertEqual(parse("fissures -tc").lang, "tc")
            self.assertEqual(i18n.normalize_lang("zh-Hant"), "tc")
            survival = term("MT_SURVIVAL", "name")
            self.assertEqual(survival.source_key, "/Lotus/Language/Missions/MissionName_Survival")
            self.assertIn(survival.source, {"pep_tc", "client_tc"})
            self.assertEqual(survival.resolved_locale, "tc")
            unknown = term("asset:/lotus/no_such_asset", "name")
            self.assertEqual((unknown.text, unknown.resolved_locale), ("", None))
            self.assertEqual(unknown.display(), "官方名稱暫缺")
            self.assertEqual(
                term("/Lotus/Language/Game/Faction_GrineerUC", "text").source,
                "pep_only",
            )
            self.assertEqual(
                term("/Lotus/Language/Game/Faction_CorpusUC", "text").source,
                "pep_only",
            )
            self.assertEqual(
                term(
                    "/Lotus/Language/Relics/VoidProjectionName",
                    "text",
                    parameters={"ERA": "古紀", "CATEGORY": "A1"},
                ).text,
                "古紀 A1 遺物",
            )
            self.assertIn("來源：外觀預覽", _panel_sample()[2])
            self.assertTrue(all(row for row in _panel_sample()[1]))
        active = self.root / "assets/locale-tc/active.json"
        active.unlink()
        self.assertEqual(list((await self.locales.request()).configs), ["cn", "en"])
        self.assertIn("tc", new.configs)

    async def test_font_snapshot_and_whole_reply_downgrade(self):
        host = plugin.WarframeSDJK.__new__(plugin.WarframeSDJK)
        host.asset_packs, host.renderer = self.manager, self.renderer
        host._render_mode_for = lambda event: "image"
        host.cfg = self.cfg
        removed = []

        def cleanup(path, delay=0):
            removed.append(path)
            if delay == 0:
                Path(path).unlink(missing_ok=True)

        host._schedule_card_cleanup = cleanup
        await self.put("locale-tc")
        await self.put("fonts-sc-enhanced")
        panel = WebPanel(host, "tc-fixture")
        host.locales = self.locales

        async def body():
            return {}

        panel._body = body
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):

            async def deliver(pages, flag="-t", *, title="後頁", first=True, qq=None):
                event = Event(
                    platform="fixture" if qq is None else "qq_official",
                    private=bool(qq),
                    text=f"fissures {flag}",
                )
                cards = ([("前頁", ["◆ 測試：第一頁"])] if first else []) + [(title, pages)]
                if qq is not None:
                    cards = [(f"第{i}頁", [f"完整正文 {i}"]) for i in range(1, 6 if qq else 7)]
                    cards[-1][1].extend(pages)
                reply = Reply(
                    pages=cards,
                    footer="平台：PC",
                    whisper=["/w FixtureTrader hello"],
                    extra_text="https://wiki.warframe.com/",
                    actions=[Action("複製", "fissures -tc", mode="copy")],
                )
                results = [
                    row async for row in host._build_results(event, reply, parse(event.message_str))
                ]
                return [seg for row in results for seg in row.chain]

            segments = await deliver(["◆ 測試：第二頁"])
            self.assertTrue(all(isinstance(s, Plain) for s in segments))
            message = "\n".join(s.text for s in segments)
            self.assertLess(message.index("第一頁"), message.index("第二頁"))
            for fragment in ("字型", "FixtureTrader", "https://wiki.warframe.com/", "fissures -tc"):
                self.assertIn(fragment, message)
            self.assertEqual(message.count("尚未安裝繁體中文字型"), 1)
            self.assertNotIn("字型", "".join(s.text for s in await deliver(["第二頁"], "-w")))
            for private in (False, True):
                with self.subTest(qq_private=private):
                    segments = await deliver([], qq=private)
                    self.assertTrue(all(isinstance(s, Plain) for s in segments))
                    message = "\n".join(s.text for s in segments)
                    for i in range(1, 6 if private else 7):
                        self.assertIn(f"完整正文 {i}", message)
                    for fragment in ("FixtureTrader", "https://wiki.warframe.com/", "fissures -tc"):
                        self.assertIn(fragment, message)
                    self.assertEqual(message.count("尚未安裝繁體中文字型"), 1)
            preview = await panel.theme_preview()
            self.assertNotIn("png", preview)
            self.assertIn("來源：外觀預覽", preview["text"])
            status = await panel.asset_packs_status()
            states = {r["pack_id"]: r.get("consumer_state") for r in status["packs"]}
            self.assertEqual(
                (states["locale-tc"], states["fonts-tc"]), ("verified", "not_installed")
            )

        await self.put("fonts-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            fonts = await asyncio.to_thread(self.renderer.tc_fonts)
            self.assertIsNotNone(fonts)
            for slot, style in (("regular", "Regular"), ("bold", "Bold")):
                self.assertEqual(fonts.get(slot, 20).getname(), ("Noto Sans CJK TC", style))
                self.assertEqual(len(getattr(fonts, slot + "_cmap")), 44810)
            with patch.object(render._Fonts, "SYSTEM", [DATA / "fonts/NotoSansCJK-Regular.ttc"]):
                segments = await deliver(["◆ 測試：第二頁"])
            self.assertEqual(sum(isinstance(s, Image) for s in segments), 2)
            removed.clear()
            segments = await deliver(["◆ 測試：第二頁 U+" + chr(0x10FFFD)])
            self.assertTrue(all(isinstance(s, Plain) for s in segments))
            self.assertEqual(len(removed), 1)
            self.assertFalse(Path(removed[0]).exists())
            self.assertIn("第二頁", "".join(s.text for s in segments))
            wide_title = "完整標題" * 100 + chr(0x10FFFD)
            for title, lines, first, expected in (
                ("暱稱", ["◆ 玩家：A🦊B"], False, "A🦊B"),
                ("暱稱", ["◆ 玩家：A🦊B"], True, "A🦊B"),
                (wide_title, ["完整正文"], True, wide_title),
            ):
                with self.subTest(title=title[:12], first=first):
                    removed.clear()
                    segments = await deliver(lines, title=title, first=first)
                    self.assertTrue(all(isinstance(s, Plain) for s in segments))
                    self.assertIn(expected, "\n".join(s.text for s in segments))
                    self.assertEqual(len(removed), int(first))
                    self.assertTrue(all(not Path(path).exists() for path in removed))
            for private, last_page in ((False, 6), (True, 5)):
                with self.subTest(verified_qq_private=private):
                    segments = await deliver(["◆ 玩家：A🦊B"], qq=private)
                    self.assertTrue(all(isinstance(s, Plain) for s in segments))
                    message = "\n".join(s.text for s in segments)
                    self.assertIn(f"完整正文 {last_page}", message)
                    self.assertIn("A🦊B", message)
                    self.assertIn("FixtureTrader", message)
                    self.assertIn("https://wiki.warframe.com/", message)
                    self.assertIn("fissures -tc", message)
                    regular = await deliver([], qq=private)
                    self.assertIn("QQ 回覆頁數額度", regular[0].text)
            states = {
                r["pack_id"]: r.get("consumer_state")
                for r in (await panel.asset_packs_status())["packs"]
            }
            self.assertEqual(states["fonts-tc"], "verified")
            preview = await panel.theme_preview()
            self.assertTrue(preview["png"].startswith("data:image/png;base64,"))

    async def test_official_templates_bind_before_display(self):
        await self.put("locale-tc")
        key = "/Lotus/Language/Relics/VoidProjectionName"
        card = "/Lotus/Powersuits/Archwing/StealthJetPack/GravInstabilityAugmentCard"
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            with self.subTest("raw language key"):
                self.assertEqual(de_worldstate.item_name_opt_ex(key), (None, False))
            with self.subTest("indexed asset description"):
                self.assertEqual(
                    term(card, "description", parameters={"val": 3}).text,
                    "星體震盪強化：黑洞可以削弱範圍內的熱能並完全凍結附近的敵人 3 秒。",
                )
                unbound = term(card, "description")
                self.assertEqual(
                    (unbound.text, unbound.fallback_reason), ("", "missing_parameters")
                )

    async def test_market_refinement_filters_use_order_subtypes(self):
        from core.parser import parse_wm

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            for word, subtype in (
                ("完整", "intact"),
                ("優良", "exceptional"),
                ("無瑕", "flawless"),
                ("光輝", "radiant"),
            ):
                q = parse_wm(["Lith", "A1", word])
                self.assertEqual(
                    (q.item, q.refinement, q.refinement_word), ("Lith A1", subtype, word)
                )

    async def test_lich_official_input_filters_and_unknown_damage(self):
        from core.commands.riven import RivenCommands
        from core.api_client import WarframeClient
        from unittest.mock import AsyncMock

        await self.put("locale-tc")
        host = RivenCommands()
        client = host.client = WarframeClient.__new__(WarframeClient)
        client._aliases = {"lich_items": {"Tenet Arca Plasmor": "tenet_arca_plasmor"}}
        client.lich_weapon_info = lambda slug: {"en": "Tenet Arca Plasmor", "type": "sister"}
        client.wm_lich_auctions = AsyncMock(
            return_value=[
                {
                    "buyout_price": price,
                    "starting_price": price,
                    "item": {"damage": damage, "element": element, "having_ephemera": eph},
                    "owner": {"ingame_name": name, "reputation": float("inf")},
                }
                for name, price, damage, element, eph in (
                    ("MatchedSeller", 250, 56, "electricity", True),
                    ("OtherElement", 101, 59, "heat", True),
                    ("NoEphemera", 102, 60, "electricity", False),
                    ("UnknownEphemera", 103, 60, "electricity", "false"),
                    ("BadDamage", 20, "?", "electricity", True),
                )
            ]
        )
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            reply = await host._h_xh(parse("xh 教條 弧電離子槍 電擊 ５０％ 幻紋"), None, "pc")
            self.assertEqual(client.wm_lich_auctions.await_args.args[0], "tenet_arca_plasmor")
            body = "\n".join(reply.lines)
            self.assertIn("250p", body)
            self.assertIn("56%", body)
            for other in ("101p", "102p", "103p", "20p"):
                self.assertNotIn(other, body)

    async def test_s1_de_region_and_english_reward_foundation(self):
        from core import drops, formatters

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            for region, name in {
                "Lua": "月球",
                "Deimos": "火衛二",
                "Kuva Fortress": "赤毒要塞",
                "Zariman": "扎日曼",
                "Veil": "面紗毗鄰星",
                "Sanctum": "解剖聖堂",
                "Höllvania": "霍爾瓦尼亞",
                "Duviri": "渡域",
            }.items():
                self.assertEqual(de_worldstate.planet_name(region), name)
            self.assertEqual(term("SolNode413", "name").text, "")
            self.assertEqual(de_worldstate._node_name("SolNode0"), "節點名稱暫缺")
            self.assertEqual(de_worldstate._node_name("SolNode413"), "節點名稱暫缺（Void）")
            self.assertEqual(de_worldstate._node_name("SolNode714"), "Sanctum Anatomica（Deimos）")
            self.assertEqual(formatters.relic_asset_name("Lith", "K5"), "古紀 K5 遺物")
            self.assertEqual(drops.relic_lookup_key("後紀 A12 遺物"), "axi a12")
            self.assertEqual(
                formatters.relic_reward_name("Citrine Prime 蓝图"), "Citrine Prime 藍圖"
            )
            self.assertIn("瘟疫之星", drops.place_tc("活动 · 瘟疫之星 · Hemocyte（活动开放时）"))
            self.assertIn(
                "火衛二 · 魔裔禁地", drops.place_tc("火卫二 · 魔胎之境 · Level 30 - 40 隔离库")
            )

    async def test_s1_oracle_bounty_keeps_tier_when_node_name_is_missing(self):
        from core import formatters

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            melica = {
                "node": "SolNode233",
                "challenge": "/Lotus/Types/Challenges/Zariman/ZarimanFindMelicaCacheChallenge",
            }
            cycle = {
                "rot": "A",
                "bounties": {"ZarimanSyndicate": [{"node": "SolNode232"}, melica]},
            }
            _, named_overview = formatters.fmt_bounties([], cycle=cycle)
            _, named_detail = formatters.fmt_bounties([], "扎日曼", cycle)
            melica["node"] = "SolNode413"
            _, overview = formatters.fmt_bounties([], cycle=cycle)
            _, detail = formatters.fmt_bounties([], "扎日曼", cycle)

            challenge = "給\u00a0Melica\u00a0鼓舞士氣"
            missing = "節點名稱暫缺（Void）"
            self.assertIn(f"　▸ {missing}｜60-65級", overview)
            self.assertIn(f"　　任務：{challenge}", overview)
            rotation = next(line for line in named_overview if "部件輪換" in line)
            self.assertIn("Gyre 機體 藍圖", rotation)
            self.assertIn(rotation, overview)

            named_tier = next(i for i, line in enumerate(named_detail) if challenge in line)
            tier = next(i for i, line in enumerate(detail) if challenge in line)
            self.assertIn(missing, detail[tier])
            self.assertTrue(detail[tier].endswith("｜60-65級"), detail[tier])
            self.assertIn("颯金獎章", detail[tier])
            self.assertIn("Gyre 機體 藍圖", named_detail[named_tier + 1])
            self.assertEqual(detail[tier + 1], named_detail[named_tier + 1])

    async def test_s1_arbitration_displays_missing_node_and_known_region(self):
        from core.commands.arbitration import ArbitrationCommands, _arb_cells

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            expected = {"SolNode0": "節點名稱暫缺", "SolNode413": "節點名稱暫缺（Void）"}
            sched = {"startTs": 1_795_824_000, "nodes": list(expected), "seq": [0, 1]}

            async def fetch():
                return sched, {}, {}

            commands = ArbitrationCommands()
            commands._arb_fetch = fetch
            for i, (node, label) in enumerate(expected.items()):
                with self.subTest(node=node):
                    self.assertEqual(_arb_cells({}, node, {})[0], label)
                    with patch("time.time", return_value=sched["startTs"] + i * 3600 + 60):
                        reply = await commands._h_arbitration(parse("arbitration"), None, "pc")
                    self.assertIn(f"{label}　", reply.lines[0])

    async def test_s1_fissure_card_uses_same_node_english_mission_foundation(self):
        from core import formatters

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            expected = {"SolNode0": "節點名稱暫缺", "SolNode413": "節點名稱暫缺（Void）"}
            rows = de_worldstate._parse_fissures(
                {
                    "ActiveMissions": [
                        {"Node": node, "Modifier": "VoidT1", "Expiry": {"$date": "2099-01-01"}}
                        for node in expected
                    ]
                }
            )
            card = render.CardPage("fissures", "fissure", "VOID FISSURES")
            _, lines = formatters.fmt_fissures(rows, semantic=card)
            for row, (line, cells, _) in zip(rows, card.tables[0].members[1:], strict=True):
                with self.subTest(node=row["nodeKey"]):
                    label = expected[row["nodeKey"]]
                    self.assertEqual(row["missionType"], "Ancient Retribution")
                    self.assertEqual(cells[1:3], ("Ancient Retribution", label))
                    self.assertIn(f"Ancient Retribution　{label}　", lines[line])
            self.assertEqual(
                de_worldstate.fissure_mission("SolNode413", "MT_UNKNOWN_FIXTURE")[0],
                "官方名稱暫缺",
            )

    async def test_s1_acrichis_missing_name_and_eterna_stock(self):
        from core import drops, formatters

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            item = {"path": "/Lotus/Types/Testing/UnlistedAcrithisItem", "price": 7}
            _, lines = formatters.fmt_acrichis_week({"items": [item]})
            self.assertIn("· 官方名稱暫缺　7 悲愴箍", lines)
            _, lines = formatters.fmt_acrichis_week(
                {"items": [dict(item, official_en="Verified Offering")]}
            )
            self.assertIn("· Verified Offering　7 悲愴箍", lines)

            path = "/Lotus/StoreItems/Types/Game/Projections/T5VoidProjectionImmortalOmniA"
            vault = de_worldstate._parse_prime_vault(
                {"PrimeVaultTraders": [{"Manifest": [{"ItemType": path}]}]}, 1
            )
            (row,) = vault["items"]
            self.assertEqual(row["name"], "鎮魂 永恆 遺物")
            self.assertEqual(vault["unnamed"], [])
            self.assertEqual(drops.varzia_item_key(row), "requiem eterna")
            self.assertEqual(formatters.relic_en_key(row["name"]), "requiem eterna")
            self.assertTrue(
                any(row["name"] in line for line in formatters.fmt_prime_vault(vault)[1])
            )

    async def test_frozen_members_and_round_trip(self):
        from zipfile import ZipFile

        self.assertEqual(
            set(asset_packs.load_manifest(DATA)),
            {
                ("locale-tc", "1.0.0"),
                ("locale-tc", "1.0.1"),
                ("locale-tc", "1.1.0"),
                ("locale-tc", "1.1.1"),
                ("wiki-intro", "1.0.1"),
                *((name, "1.0.0") for name in ("fonts-tc", "fonts-sc-enhanced", "wiki-intro")),
            },
        )
        with ZipFile(Path(ASSETS) / TC_ARCHIVE) as archive:
            self.assertEqual(
                set(archive.namelist()),
                {
                    "locale.json",
                    "terms.json",
                    "ui.json",
                    "panel.json",
                    "commands.json",
                },
            )
            self.assertEqual(json.loads(archive.read("locale.json"))["protocol"], 3)
            terms = archive.read("terms.json").decode()
            self.assertNotRegex(terms, r"<(?:[A-Z][A-Z0-9_]+|Retro_TM)>")
            self.assertNotIn("<SHARD_GREEN_SIMPLE>", terms)
            self.assertEqual(
                i18n.strip_de_icons(
                    "<WARNING>  {name}  <CREDITS>  reward <lower>\n<RETRO_TM> next"
                ),
                "{name} reward <lower>\nnext",
            )
        for pack in ("fonts-sc-enhanced", "wiki-intro", "locale-tc", "fonts-tc"):
            version = self.manager._descriptor(pack).version
            self.assertEqual((await self.put(pack))["active_version"], version)

    async def test_protocol3_coexistence_and_protocol2_rollback(self):
        from shutil import copyfile
        from test_asset_packs import BASE, chunks, french_locale, pack, sha
        from test_card_locale_audit import AuditHost, AuditRenderer, prepare_player_host
        from zipfile import ZipFile

        from core import baro
        from core.formatters import format_countdown, format_currency
        from core.ui_messages import validate_messages

        old_path = Path(ASSETS) / "locale-tc-1.0.0.zip"
        old_archive = old_path.read_bytes()
        descriptor = self.manager._descriptor("locale-tc", "1.0.0")
        self.assertEqual(
            sha(old_archive), "f58dc6edc71dece84d1816c8da23dbcaffb9cab244627dab1f792a81f4fc1b15"
        )
        self.assertEqual(descriptor.archive_sha256, sha(old_archive))
        self.assertEqual(
            self.manager._descriptor("locale-tc", "1.0.1").archive_sha256,
            "b43857911192fe7fe3b7eb16eff851d4857e98409c07c5d9f20fb67987a57b3a",
        )
        with ZipFile(old_path) as archive:
            members = {name: archive.read(name) for name in descriptor.files}
        self.assertEqual(json.loads(members["locale.json"])["protocol"], 2)
        import io

        snapshot = asset_packs.PackSnapshot(
            descriptor.version, {name: io.BytesIO(raw) for name, raw in members.items()}
        )
        old_locale = i18n._decode_locale(descriptor.pack_id, snapshot, descriptor)
        self.assertEqual(set(old_locale.commands), set(COMMAND_ALIASES))
        self.assertEqual(
            old_locale.panel["command.wfplan.summary"],
            self.panel_dictionary()["command.wfplan.summary"],
        )
        commands = json.loads(members["commands.json"])
        self.assertEqual(commands["routes"]["voidtrader"]["filters"], [])

        # 保留旧版命令和词表，补齐协议 2 通用校验所需的 UI 后生成独立测试包。
        with ZipFile(Path(ASSETS) / TC_ARCHIVE) as archive:
            reviewed_messages = json.loads(archive.read("ui.json"))
        messages = json.loads(members["ui.json"])
        messages["coda.vendor_note"] = reviewed_messages["coda.vendor_note"]
        _, missing = validate_messages(messages)
        messages.update({key: reviewed_messages[key] for key in missing})
        members["ui.json"] = json.dumps(messages, ensure_ascii=False).encode()
        fixture_version = "0.0.0"
        legacy_fixture, fixture_archive, _ = pack(
            fixture_version,
            members=members,
            kind="locale",
            pack_id="locale-tc",
            locale_protocol=2,
            download_urls=[f"{asset_packs.OFFICIAL_BASE}/test/locale-tc-{fixture_version}.zip"],
            base_fingerprints={
                name: sha((DATA / name).read_bytes()) for name in descriptor.base_fingerprints
            },
        )

        package = self.root / "data"
        package.mkdir()
        manifest = json.loads((DATA / asset_packs.MANIFEST).read_bytes())
        french, raw, _ = french_locale()
        conflict, conflicting_raw, _ = french_locale("0.9.0", alias="幫助")
        admin_conflict, conflicting_admin, _ = french_locale(
            "0.9.1", admin_words=(("platform", "on"),)
        )
        for row in (french, conflict, admin_conflict):
            row["base_fingerprints"] = {BASE: sha((DATA / BASE).read_bytes())}
        manifest["packs"].extend((legacy_fixture, french, conflict, admin_conflict))
        for desc in manifest["packs"]:
            for name in desc["base_fingerprints"]:
                path = package / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    copyfile(DATA / name, path)
        (package / asset_packs.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        self.manager.package_data = package
        panel = WebPanel(
            SimpleNamespace(asset_packs=self.manager, locales=self.locales, cfg=self.cfg), "s5"
        )
        initial = await panel.panel_language()
        self.assertEqual({row["id"] for row in initial["installable_locales"]}, {"tc", "fr"})
        self.assertEqual(initial["saved_language"], None)
        self.assertEqual(initial["card_language_status"]["saved_language"], "tc")
        missing = await self.locales.request()
        with i18n.use_registry(missing):
            self.assertEqual(parse("wfhelp -fra").unavailable_locale, "fr")

        async def archive_blocks(data):
            for offset in range(0, len(data), asset_packs.BLOCK):
                yield data[offset : offset + asset_packs.BLOCK]

        with offline():
            with self.assertRaisesRegex(asset_packs.AssetPackError, "^base_mismatch$"):
                await self.manager.import_local_archive(
                    "locale-tc", archive_blocks(old_archive), version="1.0.0"
                )
            self.assertFalse((self.root / "assets/locale-tc/1.0.0").exists())
            installed = await self.manager.import_local_archive(
                "locale-tc", archive_blocks(fixture_archive), version=fixture_version
            )
        self.assertEqual(installed["active_version"], fixture_version)
        await self.manager.import_local_archive("locale-fr", chunks(raw))
        legacy = await self.locales.request()
        self.assertEqual(legacy.views["tc"].protocol, 2)
        self.assertEqual(legacy.views["fr"].protocol, 3)

        ready, changed = asyncio.Event(), asyncio.Event()

        async def old_request():
            with i18n.use_registry(legacy), i18n.use_lang("tc"):
                ready.set()
                await changed.wait()
                self.assertEqual(i18n.locale_view().version, fixture_version)
                self.assertEqual(term("MT_SURVIVAL", "name").resolved_locale, "tc")
                self.assertEqual(parse("aide -fra").lang, "fr")

        pending = asyncio.create_task(old_request())
        await ready.wait()
        try:
            await self.put("locale-tc")
            active = await self.locales.request()
            self.assertEqual(active.views["tc"].protocol, 3)
            self.assertIs(active.views["fr"], legacy.views["fr"])
        finally:
            changed.set()
            await pending
        with self.assertRaisesRegex(asset_packs.AssetPackError, "locale_conflict"):
            await self.manager.import_local_archive(
                "locale-fr", chunks(conflicting_raw), version="0.9.0"
            )
        self.assertFalse((self.root / "assets/locale-fr/0.9.0").exists())
        with self.assertRaisesRegex(asset_packs.AssetPackError, "^locale_conflict$"):
            await self.manager.import_local_archive(
                "locale-fr", chunks(conflicting_admin), version="0.9.1"
            )
        self.assertFalse((self.root / "assets/locale-fr/0.9.1").exists())
        self.assertIs(active, await self.locales.request())

        host = AuditHost(self.root, AuditRenderer(self.root / "rollback-cards", False))
        self.addAsyncCleanup(host.asset_packs.close)
        self.addAsyncCleanup(host.client._http.aclose)
        prepare_player_host(host)
        host.cfg = self.cfg
        host.asset_packs = self.manager
        host.locales = self.locales
        host.render_mode = "text"
        switch_event = Event(platform="fixture", text=".on push")
        with patch.object(host.groups, "set_switch", wraps=host.groups.set_switch) as switch:
            replies = [reply async for reply in host.on_message(switch_event)]
        switch.assert_awaited_once_with(switch_event.unified_msg_origin, "推送", True)
        self.assertTrue(replies and switch_event.stopped)
        self.assertTrue(host.groups.get(switch_event.unified_msg_origin)["push"])
        await self.put("fonts-sc-enhanced")
        with i18n.use_registry(active), i18n.use_lang("francais"):
            self.assertEqual(parse("aide -pc -fra").platform, "pc")
            self.assertEqual((parse("aide").command, parse("幫助").command), ("help", "help"))
            self.assertIsNone(parse("幫助 -fra").command)
            self.assertIsNone(parse("aide -tc").command)
            self.assertEqual(term("MT_SURVIVAL", "name").text, "Survie")
            self.assertEqual(term("/lotus/types/s5/fallback", "name").resolved_locale, "en")
            self.assertEqual(term("asset:/lotus/s5_missing", "name").display(), "Nom indisponible")
            self.assertEqual(term("MT_SURVIVAL", "name", "tc").resolved_locale, "tc")
            self.assertEqual(i18n.upstream_lang("wm"), "fr")
            self.assertEqual(format_currency("credits", 12000, "compact"), "12,000 crédits")
            self.assertEqual(format_countdown(3660, "compact"), "1h 1m")
            parsed = parse('traduire "fusil local" -fra')
            query = await host._h_translate(parsed, None, "pc")
            self.assertIn("Fusil dessai", query.raw_text)
            event = Event(platform="fixture", private=True, text="aide -fra -t")
            reply = await host._h_help(parse(event.message_str), event, "pc")
            self.assertIn("Liste des commandes", reply.title)
            path, wants_fonts = await asyncio.to_thread(
                self.renderer.render_with_asset_fonts,
                reply.title,
                reply.lines,
                reply.footer,
                semantic=reply.card_page(0),
            )
            self.assertFalse(wants_fonts)
            self.assertTrue(path and Path(path).is_file())
            await host._handle_admin(event, ".langue francais")
            self.assertEqual(host.groups.lang(event.unified_msg_origin), "fr")
        self.cfg.update(panel_language="francais")
        self.run_panel_node(
            self.panel_dictionary(),
            "external_choices",
            {
                "initial": initial,
                "active": await panel.panel_language(),
                "catalogs": WebPanel._command_catalogs(active),
            },
        )
        _ = await self.manager.rollback_pack("locale-tc")
        restored = await self.locales.request()
        self.assertEqual(restored.views["tc"].protocol, 2)
        self.assertEqual(restored.views["tc"].version, fixture_version)
        self.assertIs(restored.views["fr"], active.views["fr"])
        forecast = Event(platform="fixture", text="虛空商人 預測")
        forecast.unified_msg_origin = "fixture:GroupMessage:legacy-tc"
        forecast.audit_image = False
        with offline(), i18n.use_registry(restored), i18n.use_lang("tc"):
            self.assertIsNone(
                i18n.locale_view().command_filters.get(("voidtrader", "operation", "預測"))
            )
            with patch.object(baro, "predict", return_value=[]) as predict:
                replies = [reply async for reply in host.on_message(forecast)]
            predict.assert_called_once()
            self.assertTrue(replies and forecast.stopped)
            self.assertIn(
                i18n.format_ui("baro.predict_title"),
                "\n".join(segment.text for reply in replies for segment in reply.chain),
            )
            help_page = await host._h_help(parse("幫助"), forecast, "pc")
            self.assertTrue(any("虛空商人" in line for line in help_page.lines))
        self.cfg.update(default_language="francais", panel_language="francais")
        await self.manager.uninstall_pack("locale-fr")
        after = await panel.panel_language()
        self.assertEqual(
            (
                after["saved_language"],
                after["effective_language"],
                after["reason"],
                after["recovery_action"],
            ),
            ("francais", "zh", "pack_unavailable", "restore_language_pack"),
        )
        self.assertEqual(self.cfg["default_language"], "francais")
        with i18n.use_registry(await self.locales.request()):
            status = host._resolve_language_status(parse("help"), event.unified_msg_origin)
            self.assertEqual((status["saved_language"], status["effective_language"]), ("fr", "zh"))

    async def test_panel_install_jobs_verify_after_cooldown_and_retry(self):
        now = 500.0
        self.manager.clock = lambda: now
        reached, release = asyncio.Event(), asyncio.Event()
        urls = {
            self.manager._descriptor(pack).download_urls[0]: pack
            for pack in ("locale-tc", "fonts-tc")
        }
        requests = []

        async def respond(req):
            pack = urls[str(req.url)]
            requests.append(pack)
            if pack == "fonts-tc" and requests.count(pack) == 1:
                reached.set()
                await release.wait()
                return httpx.Response(503)
            version = self.manager._descriptor(pack).version
            raw = (Path(ASSETS) / f"{pack}-{version}.zip").read_bytes()
            return httpx.Response(200, stream=httpx.ByteStream(raw))

        self.manager.transport = lambda _: httpx.MockTransport(respond)
        host = SimpleNamespace(cfg=self.cfg, asset_packs=self.manager, locales=self.locales)
        panel = WebPanel(host, "tc-install-fixture")
        command = {}

        async def body():
            return command

        panel._body = body

        async def start(pack_id, retry=False):
            command.update(pack_id=pack_id, retry=retry)
            return await panel.asset_pack_install()

        async def wait_state(pack_id, state, *, consumer=None):
            async def read():
                while True:
                    rows = (await panel.asset_packs_status())["packs"]
                    row = next(row for row in rows if row["pack_id"] == pack_id)
                    if row["state"] == state and (
                        consumer is None or row["consumer_state"] == consumer
                    ):
                        return row
                    self.assertIn(row["state"], {"running", "installed", state}, row)
                    await asyncio.sleep(0.01)

            return await asyncio.wait_for(read(), timeout=15)

        with offline():
            locale_job = await start("locale-tc")
            self.assertEqual(locale_job["state"], "running")
            self.assertEqual(
                (await wait_state("locale-tc", "installed", consumer="verified"))["active_version"],
                "1.1.1",
            )
            first = await start("fonts-tc")
            await asyncio.wait_for(reached.wait(), timeout=5)
            self.assertEqual(await start("fonts-tc", retry=True), first)
            release.set()
            failed = await wait_state("fonts-tc", "failed")
            self.assertEqual((failed["last_error"], failed["retry_after"]), ("http_error", 60))
            self.assertEqual(
                await start("fonts-tc", retry=True),
                {
                    "state": "cooldown",
                    "error": "http_error",
                    "retry_after": 60,
                    "code": "assets.http_error",
                    "params": {"pack_id": "fonts-tc"},
                },
            )
            now += 59
            self.assertEqual((await start("fonts-tc", retry=True))["retry_after"], 1)
            self.assertEqual(requests, ["locale-tc", "fonts-tc"])
            now += 1
            retry = await start("fonts-tc", retry=True)
            self.assertEqual(retry["state"], "running")
            self.assertNotEqual(retry["job_id"], first["job_id"])
            verified = await wait_state("fonts-tc", "installed", consumer="verified")
            self.assertEqual((verified["consumer_state"], verified["retry_after"]), ("verified", 0))
            self.assertEqual(requests, ["locale-tc", "fonts-tc", "fonts-tc"])
            self.assertEqual((await panel.panel_language())["available_locales"][-1]["id"], "tc")

    def test_complete_panel_catalog_and_node_round_trip(self):
        rows = self.panel_dictionary()
        coverage = validate_panel(rows, PAGE)
        self.assertEqual(rows["field.de_prefer_ipv6.label"], "直連 DE 官方世界狀態時優先使用 IPv6")
        self.assertIn("改用 IPv4", rows["field.de_prefer_ipv6.hint"])
        self.assertEqual(
            coverage,
            {
                name: {"reviewed": count, "total": count}
                for name, count in (
                    ("words", 1345 if MODERN else 1349),
                    ("formats", 316),
                    ("fields", 92 if MODERN else 94),
                    ("manual", 746),
                    ("dynamic", 53),
                )
            },
        )
        sample = "format.0_h_ago"
        for broken, pattern in (
            ({key: value for key, value in rows.items() if key != sample}, "缺少"),
            ({**rows, "unknown": "未知"}, "多出"),
            ({**rows, sample: "稍早"}, "模板參數"),
            ({**rows, sample: "{arg0} 小時前（{extra}）"}, "模板參數"),
        ):
            with self.assertRaisesRegex(ValueError, pattern):
                validate_panel(broken, PAGE)
        self.run_panel_node(rows)
        self.run_panel_node(rows, "settings_validation")

    def panel_dictionary(self):
        import io
        from zipfile import ZipFile

        desc = self.manager._descriptor("locale-tc", "1.1.1")
        path = Path(ASSETS) / TC_ARCHIVE
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), desc.archive_sha256)
        with ZipFile(path) as archive:
            members = {name: io.BytesIO(archive.read(name)) for name in desc.files}
        snapshot = asset_packs.PackSnapshot(desc.version, members)
        return dict(i18n._decode_locale(desc.pack_id, snapshot, desc).panel)

    def run_panel_node(self, rows, scenario=None, fixture=None):
        if not (node := shutil.which("node")):
            self.skipTest("Node.js 未安裝")
        attempt = subprocess.run(
            [node, "-e", PANEL_NODE],
            input=json.dumps(
                [
                    PAGE.read_text(encoding="utf-8"),
                    visible_panel_rows(rows, PAGE),
                    panel_catalog(PAGE),
                    scenario,
                    fixture,
                ]
            ),
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(attempt.returncode, 0, attempt.stderr)
        print(attempt.stdout.strip())

    def test_production_subscription_windows(self):
        windows = (
            {"start": 22, "end": 8, "days": [5]},
            {"start": 8, "end": 22},
            {"start": 23, "end": 23, "days": [7, 1, 3]},
            {"at_hour": 19},
            {"days": [2]},
            {"start": 0, "end": 0},  # 历史全天窗口
        )
        rows = [
            Subscription("group", "pc", "裂隙", windows=window, created_at=i)
            for i, window in enumerate(windows)
        ]
        fixture = subscriptions(SimpleNamespace(all=lambda: rows), reveal=True)
        self.run_panel_node(self.panel_dictionary(), "window", fixture)

    def test_production_subscription_filter(self):
        rows = [Subscription(f"group-{i}", "pc", "裂隙") for i in range(4)]
        fixture = subscriptions(SimpleNamespace(all=lambda: rows), reveal=True)
        self.run_panel_node(self.panel_dictionary(), "filter", fixture)

    def test_production_engine_check(self):
        self.run_panel_node(self.panel_dictionary(), "engine")

    def test_engine_late_status_and_input_receipts(self):
        self.run_panel_node(self.panel_dictionary(), "engine_late_status")

    def test_production_riven_modes_in_three_languages(self):
        self.run_panel_node(self.panel_dictionary(), "riven_modes")

    def test_production_preview_cross_language_failure(self):
        self.run_panel_node(self.panel_dictionary(), "preview_cross")

    def test_production_preview_same_language_failure(self):
        self.run_panel_node(self.panel_dictionary(), "preview_same")

    async def test_production_preview_stale_preference_failure(self):
        self.run_panel_node(
            self.panel_dictionary(),
            "preview_stale_preference",
            await self.english_preview_fixture(),
        )

    async def test_production_preview_missing_preference_failure(self):
        self.run_panel_node(
            self.panel_dictionary(),
            "preview_missing_preference",
            await self.english_preview_fixture(load_fails=True),
        )

    async def english_preview_fixture(self, *, load_fails=False):
        class Config(dict):
            def save_config(self):
                pass

        config = Config(panel_language="en", default_language="en" if load_fails else "cn")
        host = SimpleNamespace(
            cfg=config, _config=config, locales=self.locales, renderer=self.renderer
        )
        panel = WebPanel(host, "preview-fixture")
        body = {}

        async def request_body():
            return body

        panel._body = request_body
        preference = None
        if not load_fails:
            preference = await panel.panel_language()
            body = {"changes": {"default_language": "en"}}
            self.assertEqual((await panel.settings_save())["saved"], ["default_language"])
        body = {}
        preview = await panel.theme_preview()
        self.assertEqual(preview["language"], "en", preview)
        self.assertTrue(preview["png"].startswith("data:image/png;base64,"))
        return {"preference": preference, "preview": preview}

    def test_production_install_recovery(self):
        if not (node := shutil.which("node")):
            self.skipTest("Node.js 未安裝")
        attempt = subprocess.run(
            [node, "-e", PANEL_RECOVERY_NODE],
            input=PAGE.read_text(encoding="utf-8"),
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(attempt.returncode, 0, attempt.stderr)
        print(attempt.stdout.strip())

    async def test_phase1b2_deep_calc_riven_and_scan_outputs(self):
        from test_card_locale_audit import (
            DEEP_TC_FACTS,
            AuditHost,
            AuditRenderer,
            audit_engine_response,
            player_replay,
            prepare_player_host,
            verified_ocr,
            verify_example_resolution,
            verify_player_tc,
        )

        from core import damage_calc, damage_engine, loadout_ocr
        from core.commands.vision import _ImageRejected
        from core.ui_messages import ui

        await self.put("locale-tc")
        registry = await self.locales.request()
        with (
            offline(),
            patch.object(damage_engine, "portable_response", audit_engine_response),
            i18n.use_registry(registry),
            i18n.use_lang("tc"),
        ):
            host = AuditHost(self.root, AuditRenderer(self.root / "deep-cards", True))
            self.addAsyncCleanup(host.damage_engine.close)
            self.addAsyncCleanup(host.asset_packs.close)
            self.addAsyncCleanup(host.client._http.aclose)
            prepare_player_host(host)
            for route in DEEP_TC_FACTS:
                with self.subTest(route=route):
                    example = i18n.tc_commands()[route].examples[0]
                    row = await player_replay(host, route, example + " -tc -t", "tc", None)
                    verify_example_resolution(host, route, row)
                    verify_player_tc(row, absent=True)

            fixture = verified_ocr()
            installed = fixture["_upgrade_slots"][0]
            tile = {key: installed[key] for key in ("id", "kind", "label", "box", "capacity_badge")}
            tile["rank_observation"] = {"count": 0, "maxed": False}
            serration_tc = "\u819b\u7dda"
            row = {"tile": tile["label"], "state": "installed", "name": serration_tc, "drain": 4}
            primary = {"mods": [{"name": serration_tc, "drain": 4}]}
            (confirmed,) = loadout_ocr.verify_upgrade_slots(primary, {"slots": [row]}, [tile], None)
            self.assertEqual(
                (
                    confirmed["state"],
                    confirmed["mod_name"],
                    confirmed["rank"],
                    confirmed["raw_ocr"],
                ),
                ("installed", "Serration", 0, (serration_tc,)),
            )
            arcane_tc = "\u4e3b\u8981\u6458\u9996"
            arcane_tile = {"id": "arcane", "kind": "arcane", "label": "T10", "box": tile["box"]}
            arcane_row = {"tile": "T10", "state": "installed", "name": arcane_tc}
            (confirmed_arcane,) = loadout_ocr.verify_upgrade_slots(
                {"arcanes": [{"name": arcane_tc}]}, {"slots": [arcane_row]}, [arcane_tile], None
            )
            self.assertEqual(confirmed_arcane["name_en"], "Primary Deadhead")
            self.assertEqual(confirmed_arcane["raw_ocr"], (arcane_tc,))
            raw = "OCR ambiguous token"
            (ambiguous,) = loadout_ocr.verify_upgrade_slots(
                primary, {"slots": [dict(row, name=raw)]}, [tile], None
            )
            self.assertEqual(
                (
                    ambiguous["state"],
                    ambiguous["reason"],
                    ambiguous["raw_ocr"],
                    ambiguous.get("name_en"),
                ),
                ("unknown", "mod_name_unconfirmed", (raw,), None),
            )
            lines = loadout_ocr.card_lines({"layout": {"physical_slots": [ambiguous]}})
            position = ui("scan.card_lines.row_slot", number=1, column=1)
            self.assertIn(
                f"· {position}　\u5f85\u78ba\u8a8d · " + ui("scan.observation.raw", text=raw),
                lines,
            )
            for code in ("download", "format", "bytes", "pixels"):
                expected = ui("riven.ocr.image_" + code, "tc")
                self.assertNotEqual(expected, ui("riven.ocr.image_" + code, "en"))
                for route in ("scan", "analysis"):
                    with self.subTest(rejection=code, route=route):
                        command = i18n.tc_commands()[route].aliases[0] + " -tc"
                        event = Event(platform="fixture", text=command)
                        event.audit_image = True
                        with patch.object(
                            host, "_image_data_urls", side_effect=_ImageRejected(code)
                        ) as read:
                            outputs = [result async for result in host.on_message(event)]
                        read.assert_awaited_once()
                        self.assertEqual(
                            [
                                seg.text
                                for result in outputs
                                for seg in result.chain
                                if isinstance(seg, Plain)
                            ],
                            [expected],
                        )

            inputs = (
                (
                    "en",
                    "damage Karak vs Heavy Gunner 100 Serration arcane Primary Deadhead 5 electricity60 impact90 headshot",
                ),
                (
                    "tc",
                    "\u50b7\u5bb3\u8a08\u7b97 \u5361\u62c9\u514b \u5c0d \u91cd\u578b\u6a5f\u69cd\u5175 100\u7d1a \u819b\u7dda \u8ce6\u80fd \u4e3b\u8981\u6458\u9996 5\u7d1a \u96fb\u64ca60 \u885d\u64ca90 \u7206\u982d -tc",
                ),
            )
            results = []
            for locale, command in inputs:
                with i18n.use_lang(locale):
                    parsed = parse(command)
                    self.assertEqual(parsed.command, "damage")
                    spec, names = damage_calc.parse_args(parsed.content)
                    self.assertFalse(spec["errors"] or spec["unknown"], spec)
                    weapon, _ = damage_calc.find_weapon(" ".join(names))
                    self.assertEqual(weapon["name"], "Karak")
                    self.assertEqual(spec["enemy"]["name"], "Heavy Gunner")
                    self.assertEqual([mod["name"] for mod in spec["mods"]], ["Serration"])
                    self.assertEqual(
                        [(arc["name"], arc["rank"]) for arc in spec["arcanes"]],
                        [("Primary Deadhead", 5)],
                    )
                    request = damage_engine.portable_damage_request(
                        weapon["uniqueName"],
                        spec["enemy"]["name"],
                        [
                            {
                                "slot": 0,
                                "path": spec["mods"][0]["_source_unique_name"],
                                "rank": spec["mods"][0]["max_rank"],
                            }
                        ],
                        spec,
                    )
                    results.append((request, spec["singles"], spec["physical"]))
                    if locale == "tc":
                        self.assertEqual(damage_calc._zh_or_name(spec["mods"][0]), serration_tc)
                        self.assertEqual(damage_calc._zh_or_name(spec["arcanes"][0]), arcane_tc)
                        self.assertIn("獨立 Rust 引擎", damage_engine.install_hint())
            self.assertEqual(*results)

    async def test_phase1b1_player_filters_and_push_outputs(self):
        from datetime import datetime
        from logging import getLogger

        from core import arbi, formatters, parser
        from core.commands.wiki_misc import WikiMiscCommands
        from core.push import PushDaemon
        from core.store import Subscription, SubscriptionStore

        await self.put("locale-tc")
        with i18n.use_registry(await self.locales.request()), i18n.use_lang("tc"):
            # 1. WR 繁中词条解析与显示
            parsed_wr = parser.parse("裂罅查價 絕路 暴擊機率 負變焦 3洗 -tc")
            q = parser.parse_wr(parsed_wr.content)
            self.assertEqual(q.weapon, "絕路")
            self.assertEqual(q.stats, ["crit_chance"])
            self.assertEqual(q.negatives, ["zoom"])
            self.assertEqual(q.max_rerolls, 3)
            self.assertEqual(formatters._riven_stat_cn("critical_chance"), "暴擊機率")
            self.assertEqual(formatters._riven_stat_cn("critical_damage"), "暴擊傷害")

            # 2. 订阅时间窗繁中语法 + 窗口外不投递
            w_daily = parser.parse_time_window("每天19點")
            self.assertIsNotNone(w_daily)
            self.assertEqual(w_daily.at_hour, 19)
            self.assertTrue(w_daily.allows(datetime(2026, 11, 27, 19, 30)))
            self.assertFalse(w_daily.allows(datetime(2026, 11, 27, 18, 30)))
            w_days = parser.parse_time_window("週1/3/5 23點")
            self.assertIsNotNone(w_days)
            self.assertEqual(w_days.days, {1, 3, 5})
            self.assertEqual((w_days.start, w_days.end), (23, 23))
            self.assertTrue(w_days.allows(datetime(2026, 11, 27, 23, 15)))  # Friday
            self.assertFalse(w_days.allows(datetime(2026, 11, 26, 23, 15)))  # Thursday

            # 3. 仲裁 & 赏金繁中筛选
            tasks, ratings, today, unknown = arbi.parse_filter(["防禦", "高效", "今日"])
            self.assertEqual(tasks, {"defense"})
            self.assertEqual(ratings, ("S", "A+", "A"))
            self.assertTrue(today)
            self.assertEqual(unknown, [])
            for kw in ("扎日曼", "隔離庫", "聖所", "深礦", "搶劫"):
                _, blines = formatters.fmt_bounties([], kw, {})
                self.assertNotIn("無法辨識地區", "\n".join(blines), kw)

            # 4. 1999 日历挑战计数与 Endo 数量 + Wiki 结构化属性 + 言录使 + 侵袭等级
            ch = de_worldstate.challenge_zh(
                "/Lotus/Types/Challenges/Calendar1999/CalendarKillScaldraEnemiesWithAbilitiesEasy"
            )
            self.assertIn("75", ch.get("desc", ""))
            self.assertNotIn("官方名稱暫缺", ch.get("desc", ""))
            endo, _ = de_worldstate._calendar_reward_name(
                "/Lotus/StoreItems/Upgrades/Mods/FusionBundles/CircuitSilverSteelPathFusionBundle"
            )
            self.assertEqual(endo, "6,000 內融核心")
            wlines = WikiMiscCommands._wiki_tc_structured_lines("Serration")
            self.assertTrue(any("165%" in line for line in wlines), wlines)
            self.assertEqual(formatters._steel_level("16-18"), "116-118級")

            # 5. 推送：渡域螺旋短名、英文新闻来源标注、轮换独立元素名
            class FakeClient:
                async def cycle(self, platform, name):
                    if name == "duviri":
                        return {"state": "Joy", "stateCn": "Joy", "expiry": "2026-11-28T00:00:00Z"}
                    return {}

                async def news(self, platform):
                    return [
                        {
                            "id": "n2",
                            "message": "Devstream 199",
                            "link": "https://www.warframe.com/news",
                            "message_language": "en",
                        }
                    ]

            subs = SubscriptionStore(self.root / "subs_push_tc.json")
            await subs.add(Subscription(umo="u1", platform="PC", event="双衍"))
            await subs.add(Subscription(umo="u1", platform="PC", event="新闻"))
            daemon = PushDaemon(FakeClient(), subs, lambda *a, **k: None, getLogger(__name__))
            daemon._last["PC"] = {"duviri_state": "Anger", "news_ids": ["n1"]}
            events = await daemon._snapshot_diff("PC", subs.all())
            by_ev = {ev: body for ev, _key, body in events}
            self.assertIn("「喜」（Joy）", by_ev["双衍"])
            self.assertIn("來源語言", by_ev["新闻"])
            # 轮换元素名独立取词（不含「待取得」）
            from core import calculators as calc
            from core.api_client import WarframeClient
            from core.commands.arbitration import (
                ArbitrationCommands,
                _arb_filter_description,
                _arb_selected_type_tokens,
            )
            from core.commands.market import _stat_label

            self.assertEqual(calc.tc_element_name("heat"), "火焰")
            self.assertEqual(calc.tc_element_name("magnetic"), "磁力")
            # 6. WR 繁中武器名解析 + 筛选摘要官方繁中词条
            client = WarframeClient()
            riven_hit = client._resolve_riven_from_table(
                "絕路",
                [{"zh": "绝路", "en": "Rubico", "url_name": "rubico", "group": "sniper"}],
            )
            self.assertIsNotNone(riven_hit)
            self.assertEqual(riven_hit["url_name"], "rubico")
            self.assertEqual(_stat_label("critical_chance", "rifle", "sniper"), "暴擊機率")
            self.assertEqual(_stat_label("zoom", "rifle", "sniper"), "變焦")
            # 7. 仲裁繁中筛选标题（全部 15 提示类型双向闭环 + 兼容别名）+ 隔离库赏金阶名 + Oracle 真实夹具
            from core import arbi as _arbi
            from core.commands.arbitration import _arb_types_display

            hint_types = [
                t.strip()
                for t in _arb_types_display(ArbitrationCommands._ARB_TYPES_STR).split(" / ")
            ]
            self.assertEqual(len(hint_types), 15, hint_types)
            for label in hint_types:
                self.assertTrue(label and "官方名稱暫缺" not in label, label)
                toks = label.split()
                want, _, _, bad = _arbi.parse_filter(toks, allow_ratings=False)
                self.assertFalse(bad, (label, bad))
                self.assertTrue(want, label)
                chosen = _arb_selected_type_tokens(toks, want, ArbitrationCommands._ARB_TYPES)
                self.assertEqual(_arb_filter_description(chosen), label, (label, chosen))
            for compat, expect in (
                ("資源回收", "INFESTED 資源回收"),
                ("鏡像防禦", "鏡像防禦"),
                ("聯結生存", "合相生存"),
            ):
                want, _, _, bad = _arbi.parse_filter([compat], allow_ratings=False)
                self.assertFalse(bad, (compat, bad))
                chosen = _arb_selected_type_tokens([compat], want, ArbitrationCommands._ARB_TYPES)
                self.assertEqual(_arb_filter_description(chosen), expect)
            self.assertEqual(formatters._vault_tier_name("隔离库1阶"), "1 級隔離庫賞金")
            self.assertEqual(formatters._bl("隔离库2阶"), "2 級隔離庫賞金")
            oracle_data = [
                {
                    "node": "SolNode232",
                    "challenge": "/Lotus/Types/Challenges/Zariman/ZarimanSurvivalAbove50EasyChallenge",
                }
            ]
            oracle_sum = formatters._oracle_summary("Holdfasts", "Zariman", "扎日曼", oracle_data)
            self.assertTrue(any("Tuvul 公域" in line for line in oracle_sum), oracle_sum)
            self.assertTrue(any("減少虛空污染" in line for line in oracle_sum), oracle_sum)
            self.assertFalse(
                any("Tuvul Commons" in line or "Lv " in line for line in oracle_sum), oracle_sum
            )
            from core import tents, portable_riven

            rows = tents.fornax_bounties(96706)
            for build in (formatters._oracle_region_block, formatters._oracle_summary):
                body = "".join(
                    build(
                        "TauFornax", "TauFornaxSyndicate", formatters._synd_title("TauFornax"), rows
                    )
                )
                for word in ("焚市", "長老鏽苑", "末花貴賓室", "路線 1（直進）", "路線 2（串圖）"):
                    self.assertIn(word, body)
            for token, expected in {
                "通用羊水": "通用羊膜液",
                "嵌合蒸馏液": "嵌合蒸餾物",
                "液压流体": "液壓流體",
                "终绽图章": "末花飾章",
                "筹码": "籌碼幣",
                **{f"熔城联盟 {rank} 牌": f"焚市聯盟 {rank} 牌" for rank in "JQKA"},
                "Brysko系统蓝图": "Brysko 系統 藍圖",
                "Brysko机体蓝图": "Brysko 機體 藍圖",
                "Brysko头部神经光元蓝图": "Brysko 頭部神經光元 藍圖",
            }.items():
                self.assertEqual(formatters._pool_token_en(token), expected, token)
            for kind, label in (("impact", "束縛"), ("puncture", "鑽鑿"), ("slash", "撕裂")):
                self.assertEqual(portable_riven.damage_type_label("tau_" + kind), label)
                value = term(f"/Lotus/Language/Game/DT_SENTIENT_{kind.upper()}_NoIcon", "text")
                self.assertEqual((value.text, value.source), (label, "client_tc"))
            oracle_det = formatters._oracle_region_block(
                "Holdfasts", "Zariman", "扎日曼", oracle_data
            )
            self.assertTrue(any("50-55級" in line for line in oracle_det), oracle_det)
            self.assertTrue(any("減少虛空污染" in line for line in oracle_det), oracle_det)
            self.assertTrue(any("異斥裝置" in line for line in oracle_det), oracle_det)
            self.assertFalse(
                any("Minimize Void Contamination" in line or "Lv " in line for line in oracle_det),
                oracle_det,
            )
            hex_det = formatters._oracle_region_block(
                "HexCity",
                "1999",
                "1999",
                [
                    {
                        "node": "SolNode851",
                        "challenge": "/Lotus/Types/Challenges/Vania/VaniaDestroyBackpacksVeryHard",
                    }
                ],
            )
            self.assertTrue(any("地獄洗滌：清剿隊" in line for line in hex_det), hex_det)
            self.assertTrue(any("背包殺手" in line for line in hex_det), hex_det)
            self.assertTrue(any("後背包" in line for line in hex_det), hex_det)
            self.assertTrue(any("Cyte-09 機體 藍圖" in line for line in hex_det), hex_det)
            self.assertFalse(
                any(
                    "OPEN_COLOR" in line or "COUNT" in line or "官方名稱暫缺" in line
                    for line in hex_det
                ),
                hex_det,
            )
            self.assertFalse(any("官方名稱暫缺" in line for line in oracle_det), oracle_det)
            self.assertEqual(formatters._pool_token_en("15,000 现金匣"), "15,000 現金")
            self.assertEqual(formatters._pool_token_en("30,000 现金匣"), "30,000 現金")
            self.assertEqual(formatters._pool_token_en("100000 × 筹码"), "10萬 × 籌碼幣")
            self.assertEqual(formatters._pool_token_en("65000 × 筹码"), "6.5萬 × 籌碼幣")
            self.assertEqual(formatters._pool_token_en("6000 × 赤毒"), "6000 × 赤毒")
            self.assertEqual(formatters._pool_token_en("▣Cyte-09机体蓝图"), "▣Cyte-09 機體 藍圖")
            self.assertEqual(formatters._pool_token_en("▣辐光弩炮蓝图"), "▣曼多重砲 藍圖")
            self.assertEqual(formatters._pool_token_en("加密的日记碎片"), "加密的日記碎片")
            # 全表赏金池奖励与遭遇战类型均应有译名。
            for reg_tiers in formatters._BOUNTY_POOLS.values():
                for rots in reg_tiers.values():
                    if not isinstance(rots, dict):
                        continue
                    for items in rots.values():
                        if not isinstance(items, list):
                            continue
                        for it in items:
                            nm = it.get("name") if isinstance(it, dict) else str(it)
                            if nm:
                                rendered = formatters._pool_token_en(nm)
                                self.assertNotIn("官方名稱暫缺", rendered, (nm, rendered))
            for enc_code in formatters._BOUNTY_ENC_EN:
                bt = formatters._bounty_type({"_jobFinal": [enc_code]})
                self.assertTrue(bt and "官方名稱暫缺" not in bt, (enc_code, bt))
            self.assertEqual(formatters._bounty_type({"_jobFinal": ["DynamicExterminate"]}), "殲滅")
            self.assertEqual(formatters._bounty_type({"_jobFinal": ["DynamicAssassinate"]}), "刺殺")
            self.assertEqual(formatters._bounty_type({"_jobFinal": ["DynamicPurify"]}), "淨化")
            self.assertEqual(formatters._bounty_type({"_jobFinal": ["DynamicAmbush"]}), "埋伏")
            from core.ui_messages import ui

            self.assertEqual(
                ui(
                    "arbi.table_summary_filtered",
                    filter="INFESTED 資源回收",
                    total=1,
                    zone="UTC+08:00",
                ),
                "◆ 篩選：INFESTED 資源回收｜未來 14 天共 1 場（UTC+08:00）",
            )
            # 8. Phase 1B-2 终审回归：跨会话繁中伤害输入、词条/配卡靶标参数、外接引擎 HTTP 400 英文隔离
            from core import damage_calc as dc
            from core import damage_engine
            from core.commands.riven import _card_parameters

            with i18n.use_lang("zh"):
                spec_tc, w_tc = dc.parse_args(["卡拉克", "對", "重型機槍兵", "100級", "膛線"])
                spec_en, w_en = dc.parse_args(
                    ["Karak", "vs", "Heavy", "Gunner", "100", "Serration"]
                )
                self.assertFalse(spec_tc["unknown"], spec_tc)
                self.assertEqual(spec_tc["level"], 100)
                self.assertEqual(spec_tc["level"], spec_en["level"])
                self.assertEqual(
                    (spec_tc.get("enemy") or {}).get("name"),
                    (spec_en.get("enemy") or {}).get("name"),
                )
                self.assertEqual(
                    dc.find_weapon(" ".join(w_tc))[0]["name"],
                    dc.find_weapon(" ".join(w_en))[0]["name"],
                )
                self.assertEqual(spec_tc["mods"], spec_en["mods"])
            for target_word, key, expect in (
                ("超量防護", "overguard_mode", "on"),
                ("護盾", "shield_mode", "on"),
            ):
                t_opt = {}
                rest, *_ = _card_parameters(["梵魔", target_word], target=t_opt)
                self.assertEqual(rest, ["梵魔"], (target_word, rest))
                self.assertEqual(t_opt.get(key), expect, (target_word, t_opt))
            self.assertEqual(
                ui("riven.traits.omit_overguard_for_the_default_target"),
                " 省略「超量防護」可使用預設靶標。",
            )
            self.assertEqual(
                ui("riven.traits.omit_shield_for_the_default_target"),
                " 省略「護盾」可使用預設靶標。",
            )
            self.assertNotIn("Unsupported", ui("engine.request.simulation_rejected_build_tc"))
            self.assertNotIn(
                "Grineer",
                ui("scan.card_lines.built_in_estimate_target", target="扎日曼 170級"),
            )
            self.assertEqual(
                damage_engine.EngineBuildError(
                    ui("engine.request.simulation_rejected_build_tc")
                ).args[0],
                ui("engine.request.simulation_rejected_build_tc"),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
