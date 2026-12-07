let layoutData = null;
let selectedKey = null;
let activeTab = "light";
let lightEnabled = localStorage.getItem("betop84_light_enabled") !== "false";
let currentSystemMode = { effective_mode: "win", display_label: "Win 模式", display_sublabel: "Linux 适用", override: "auto" };
const perKeyColors = {};
const stagedKeymap = { base: {}, fn: {} };
let macroSteps = [
  { type: "key", code: 4, pressed: true, delay_ms: 20 },
  { type: "key", code: 4, pressed: false, delay_ms: 20 },
];

const SVG_OK = '<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14zm3.3-8.7a.75.75 0 0 0-1.06-1.06L7 8.48 5.76 7.24a.75.75 0 0 0-1.06 1.06l1.77 1.77a.75.75 0 0 0 1.06 0l3.77-3.77z"/></svg>';
const SVG_WARN = '<svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor"><path d="M8.98 1.56a1.13 1.13 0 0 0-1.96 0L1.14 11.75A1.13 1.13 0 0 0 2.12 13.5h11.76a1.13 1.13 0 0 0 .98-1.75L8.98 1.56zM8 5.5a.75.75 0 0 1 .75.75v2.75a.75.75 0 0 1-1.5 0V6.25A.75.75 0 0 1 8 5.5zm0 6.5a.88.88 0 1 1 0-1.75.88.88 0 0 1 0 1.75z"/></svg>';
const SVG_WIN = '<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path d="M1 2.75 7 1.9v5.6H1V2.75zm7-1L15 1v6.5H8V1.75zM1 8.5h6v5.6l-6-.85V8.5zm7 0h7V15l-7-1V8.5z"/></svg>';
const SVG_MAC = '<svg width="13" height="13" viewBox="0 0 16 16" fill="currentColor"><path d="M5 3a2 2 0 1 0 0 4h1V6H5a1 1 0 1 1 1-1v1h4V5a2 2 0 1 1 4 0 2 2 0 0 1-2 2h-1v2h1a2 2 0 1 1-2 2v-1H6v1a2 2 0 1 1-2-2h1V7H4a2 2 0 0 1 1-4zm1 4v2h4V7H6zm5-2a1 1 0 1 0 1-1 1 1 0 0 0-1 1zm0 6a1 1 0 1 0 1 1 1 1 0 0 0-1-1zm-6 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"/></svg>';

function showFeedback(message, kind = "ok", rawData = null) {
  const banner = document.getElementById("feedback-banner");
  const icon = document.getElementById("feedback-icon");
  const text = document.getElementById("feedback-text");
  banner.className = "feedback-banner " + (kind === "error" ? "is-error" : "is-ok");
  icon.innerHTML = kind === "error" ? SVG_WARN : SVG_OK;
  text.textContent = message;
  banner.hidden = false;

  if (rawData !== null) {
    document.getElementById("log-box").textContent =
      typeof rawData === "string" ? rawData : JSON.stringify(rawData, null, 2);
  }
}

const isTauriApp = () => Boolean(window.__TAURI__ && window.__TAURI__.core && typeof window.__TAURI__.core.invoke === "function");

async function api(path, method = "GET", body = null) {
  if (isTauriApp()) {
    const invoke = window.__TAURI__.core.invoke;
    if (path === "/api/status") return invoke("get_status");
    if (path.startsWith("/api/battery")) return invoke("get_battery", { forceRefresh: path.includes("refresh=1") });
    if (path === "/api/layout") return invoke("get_layout");
    if (path === "/api/profile") return invoke("get_profile");
    if (path === "/api/light") return invoke("set_lighting", { req: body || {} });
    if (path === "/api/per-key") return invoke("set_per_key", { req: body || {} });
    if (path === "/api/keymap") return invoke("set_keymap", { req: body || {} });
    if (path === "/api/macro") return invoke("set_macro", { req: body || {} });
    if (path === "/api/settings") return invoke("set_settings", { req: body || {} });
    if (path === "/api/profile/import") return invoke("import_profile", { profile: body || {} });
    if (path === "/api/reset") return invoke("reset_lighting");
    throw new Error(`Unsupported Tauri IPC route: ${method} ${path}`);
  }
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  return res.json();
}

function hexToRgb(hex) {
  const v = hex.replace("#", "");
  return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)];
}

function rgbToHex(rgb) {
  if (!Array.isArray(rgb) || rgb.length < 3) return "#b83b1a";
  return (
    "#" +
    rgb
      .slice(0, 3)
      .map((c) => Math.max(0, Math.min(255, Number(c) || 0)).toString(16).padStart(2, "0"))
      .join("")
  );
}

function applyLightingControls(lg) {
  if (!lg) return;
  if (typeof lg.enabled === "boolean") lightEnabled = lg.enabled;
  if (lg.mode !== undefined && lg.mode !== 0 && lg.mode !== 20) {
    document.getElementById("light-mode").value = String(lg.mode);
  }
  if (lg.brightness !== undefined) {
    document.getElementById("light-brightness").value = String(lg.brightness);
    document.getElementById("val-brightness").textContent = String(lg.brightness);
  }
  if (lg.speed !== undefined) {
    document.getElementById("light-speed").value = String(lg.speed);
    document.getElementById("val-speed").textContent = String(lg.speed);
  }
  if (lg.direction !== undefined) {
    document.getElementById("light-direction").value = String(lg.direction);
  }
  if (lg.color !== undefined) {
    document.getElementById("light-color").value = rgbToHex(lg.color);
  }
  if (lg.rainbow !== undefined) {
    document.getElementById("light-rainbow").checked = Boolean(lg.rainbow);
  }
}

function formatWriteResult(actionName, res) {
  if (!res.ok) {
    showFeedback(`${actionName}失败：${res.error || "未知错误"}`, "error", res);
    return;
  }
  if (res.mode === "hardware") {
    showFeedback(`${actionName}成功 · 已写入键盘 (${res.hidraw})`, "ok", res);
  } else {
    showFeedback(
      `${actionName}仅模拟预览（未写入真实键盘：当前无 hidraw 权限，请运行 sudo bash scripts/install_linux_rules.sh 并重启服务）`,
      "error",
      res,
    );
  }
}

function updateStageHeader() {
  const hint = document.getElementById("stage-hint");
  const badge = document.getElementById("stage-badge");
  const layer = document.getElementById("remap-layer").value;
  if (activeTab === "light") {
    hint.textContent = lightEnabled ? "实时灯效预览 · 参数调整自动同步" : "背光已关闭（硬件 Fn 切换不会主动回传）";
    badge.hidden = true;
  } else if (activeTab === "perkey") {
    hint.textContent = "点击或回车选中按键即可独立上色";
    badge.hidden = true;
  } else if (activeTab === "keymap") {
    hint.textContent = "选择按键以修改映射（虚线按键不支持 Fn 层）";
    badge.hidden = false;
    badge.textContent = layer === "fn" ? "当前编辑：Fn 层" : "当前编辑：基础层";
  } else if (activeTab === "macro") {
    hint.textContent = "编辑按键动作序列与延时";
    badge.hidden = true;
  } else {
    hint.textContent = "防抖、休眠与配置管理";
    badge.hidden = true;
  }
}

function syncLightUiState() {
  localStorage.setItem("betop84_light_enabled", String(lightEnabled));
  const chk = document.getElementById("light-enabled");
  const group = document.getElementById("light-params-group");
  const tray = document.getElementById("kbd-tray");

  if (chk) chk.checked = lightEnabled;
  if (group) group.classList.toggle("is-disabled-group", !lightEnabled);
  if (tray) tray.classList.toggle("is-light-off", !lightEnabled);
  updateStageHeader();
  renderKeyboard();
}

function renderKeyboard() {
  if (!layoutData) return;
  const canvas = document.getElementById("kbd-canvas");
  canvas.innerHTML = "";

  const layer = document.getElementById("remap-layer").value;
  const lightRgb = hexToRgb(document.getElementById("light-color").value);
  const lightBrightness = Number(document.getElementById("light-brightness").value) / 5;
  const isRainbow = document.getElementById("light-rainbow").checked;

  for (const k of layoutData.keys) {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSelected = selectedKey && selectedKey.key_index === k.key_index;
    const isFnLocked = activeTab === "keymap" && layer === "fn" && k.fnlayer_disable;

    let cls = "keycap";
    if (isSelected) cls += " selected";
    if (isFnLocked) cls += " fn-locked";

    btn.className = cls;
    btn.style.left = (((k.rect.left - 71 + 20) / 703) * 100).toFixed(3) + "%";
    btn.style.top = (((k.rect.top - 24 + 20) / 302) * 100).toFixed(3) + "%";
    btn.style.width = ((k.rect.width / 703) * 100).toFixed(3) + "%";
    btn.style.height = ((k.rect.height / 302) * 100).toFixed(3) + "%";
    const isMac = currentSystemMode && currentSystemMode.effective_mode === "mac";
    let keyLabel = k.name;
    if (isMac) {
      if (k.name === "Win_L") keyLabel = "⌘ Cmd";
      else if (k.name === "Alt_L" || k.name === "Alt_R") keyLabel = "⌥ Opt";
    } else {
      if (k.name === "Win_L") keyLabel = "Win";
      else if (k.name === "Alt_L" || k.name === "Alt_R") keyLabel = "Alt";
    }
    btn.textContent = keyLabel;
    btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
    btn.setAttribute("aria-label", `${k.desc} 键`);

    if (activeTab === "perkey" && perKeyColors[k.key_index]) {
      const [r, g, b] = perKeyColors[k.key_index];
      const isOff = r === 0 && g === 0 && b === 0;
      if (!isOff) {
        btn.classList.add("has-dot");
        btn.style.setProperty("--dot-color", `rgb(${r},${g},${b})`);
        btn.style.setProperty("--glow", `inset 0 0 10px rgba(${r},${g},${b},0.45)`);
      }
    } else if (activeTab === "light" && lightEnabled && lightBrightness > 0) {
      const alpha = (0.18 + 0.32 * lightBrightness).toFixed(2);
      const rgb = isRainbow ? [230, 117, 69] : lightRgb;
      btn.style.setProperty("--glow", `inset 0 0 10px rgba(${rgb[0]},${rgb[1]},${rgb[2]},${alpha})`);
    } else if (activeTab === "keymap" && stagedKeymap[layer][k.key_index]) {
      btn.classList.add("has-dot");
      btn.style.setProperty("--dot-color", "var(--accent)");
    }

    btn.onclick = () => onKeyClick(k);
    canvas.appendChild(btn);
  }

  const knob = document.createElement("div");
  knob.className = "knob-widget";
  knob.setAttribute("role", "img");
  knob.setAttribute("aria-label", "物理音量旋钮");
  knob.textContent = "旋钮";
  canvas.appendChild(knob);
}

function onKeyClick(k) {
  selectedKey = k;
  if (activeTab === "perkey") {
    perKeyColors[k.key_index] = hexToRgb(document.getElementById("perkey-color").value);
  } else if (activeTab === "keymap") {
    const fnInfo = k.fnlayer_disable ? " · 不支持 Fn 层" : "";
    document.getElementById("selected-key-label").textContent =
      `${k.desc} (槽位 ${k.key_index}${fnInfo})`;
  }
  renderKeyboard();
}

function renderMacroBuilder() {
  const list = document.getElementById("macro-step-list");
  list.innerHTML = "";
  const keyOptions = layoutData ? Object.keys(HID_NAMES_BY_CODE) : [];

  macroSteps.forEach((step, idx) => {
    const row = document.createElement("div");
    row.className = "macro-row";

    const num = document.createElement("span");
    num.className = "macro-idx";
    num.textContent = `#${idx + 1}`;

    const keySel = document.createElement("select");
    keySel.setAttribute("aria-label", `步骤 ${idx + 1} 按键`);
    for (const codeStr of keyOptions) {
      const opt = document.createElement("option");
      opt.value = codeStr;
      opt.textContent = HID_NAMES_BY_CODE[codeStr];
      if (Number(codeStr) === Number(step.code)) opt.selected = true;
      keySel.appendChild(opt);
    }
    keySel.onchange = () => {
      step.code = Number(keySel.value);
      syncMacroTextarea();
    };

    const actionSel = document.createElement("select");
    actionSel.setAttribute("aria-label", `步骤 ${idx + 1} 动作`);
    [
      { val: "1", label: "按下" },
      { val: "0", label: "抬起" },
    ].forEach((a) => {
      const opt = document.createElement("option");
      opt.value = a.val;
      opt.textContent = a.label;
      if ((step.pressed ? "1" : "0") === a.val) opt.selected = true;
      actionSel.appendChild(opt);
    });
    actionSel.onchange = () => {
      step.pressed = actionSel.value === "1";
      syncMacroTextarea();
    };

    const delayInput = document.createElement("input");
    delayInput.type = "number";
    delayInput.min = "0";
    delayInput.max = "65535";
    delayInput.value = step.delay_ms;
    delayInput.setAttribute("aria-label", `步骤 ${idx + 1} 延时毫秒`);
    delayInput.style.width = "84px";
    delayInput.onchange = () => {
      step.delay_ms = Math.max(0, Number(delayInput.value) || 0);
      syncMacroTextarea();
    };

    const unit = document.createElement("span");
    unit.className = "muted-note";
    unit.textContent = "ms";

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn danger";
    delBtn.textContent = "删除";
    delBtn.onclick = () => {
      macroSteps.splice(idx, 1);
      renderMacroBuilder();
      syncMacroTextarea();
    };

    row.append(num, keySel, actionSel, delayInput, unit, delBtn);
    list.appendChild(row);
  });
  syncMacroTextarea();
}

function syncMacroTextarea() {
  document.getElementById("macro-json").value = JSON.stringify(macroSteps, null, 2);
}

const HID_NAMES_BY_CODE = {
  4: "A", 5: "B", 6: "C", 7: "D", 8: "E", 9: "F", 10: "G", 11: "H", 12: "I",
  13: "J", 14: "K", 15: "L", 16: "M", 17: "N", 18: "O", 19: "P", 20: "Q", 21: "R",
  22: "S", 23: "T", 24: "U", 25: "V", 26: "W", 27: "X", 28: "Y", 29: "Z",
  30: "1", 31: "2", 32: "3", 33: "4", 34: "5", 35: "6", 36: "7", 37: "8", 38: "9", 39: "0",
  40: "Enter", 41: "Esc", 42: "Backspace", 43: "Tab", 44: "Space",
  224: "Ctrl_L", 225: "Shift_L", 226: "Alt_L", 227: "Win_L",
};

function switchTab(nextTab) {
  activeTab = nextTab;
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    const isSel = btn.dataset.tab === activeTab;
    btn.classList.toggle("active", isSel);
    btn.setAttribute("aria-selected", isSel ? "true" : "false");
    btn.setAttribute("tabindex", isSel ? "0" : "-1");
  });
  document.querySelectorAll(".panel").forEach((p) => {
    const show = p.id === "panel-" + activeTab;
    p.classList.toggle("active", show);
    p.hidden = !show;
  });
  updateStageHeader();
  renderKeyboard();
}

let lastConnectionMode = "none";

function renderBatteryPill(battery, connMode) {
  if (connMode) lastConnectionMode = connMode;
  const pill = document.getElementById("battery-pill");
  const icon = document.getElementById("battery-icon");
  const text = document.getElementById("battery-text");
  if (!pill) return;

  if (battery && battery.available && typeof battery.level === "number") {
    const lvl = Math.max(0, Math.min(100, battery.level));
    const fillW = Math.max(1, Math.round((lvl / 100) * 10));
    const bolt = battery.charging
      ? '<path d="M8.5 4.5 6.5 8h2l-1 3.5L10.5 7.5h-2l1-3z"/>'
      : "";
    icon.innerHTML = `<svg width="16" height="12" viewBox="0 0 18 12" fill="none"><rect x="1" y="1.5" width="13" height="9" rx="2" stroke="currentColor" stroke-width="1.3"/><path d="M15.5 4.2v3.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><rect x="2.5" y="3" width="${fillW}" height="6" rx="1" fill="currentColor"/>${bolt}</svg>`;
    text.textContent = battery.charging ? `${lvl}% 充电中` : `${lvl}%`;
    pill.className = "mode-pill battery-btn " + (lvl <= 20 && !battery.charging ? "is-low" : "is-win");
    pill.title = "点击刷新键盘电量";
  } else if (lastConnectionMode === "usb") {
    icon.innerHTML = SVG_OK;
    text.textContent = "有线供电";
    pill.className = "mode-pill battery-btn is-win";
    pill.title = "USB 有线模式下不单独上报百分比电量";
  } else {
    icon.innerHTML = SVG_WARN;
    text.textContent = "电量未知";
    pill.className = "mode-pill battery-btn is-warn";
    pill.title = (battery && battery.reason) || "点击重试读取电量";
  }
}

function renderSystemModePill(sysMode) {
  if (!sysMode) return;
  currentSystemMode = sysMode;
  const pill = document.getElementById("sysmode-pill");
  const icon = document.getElementById("sysmode-icon");
  const text = document.getElementById("sysmode-text");
  const eff = sysMode.effective_mode;
  if (eff === "mac") {
    pill.className = "mode-pill is-mac";
    icon.innerHTML = SVG_MAC;
  } else if (eff === "mac_hijacked") {
    pill.className = "mode-pill is-warn";
    icon.innerHTML = SVG_WARN;
  } else {
    pill.className = "mode-pill is-win";
    icon.innerHTML = SVG_WIN;
  }
  text.textContent = `${sysMode.display_label} · ${sysMode.display_sublabel}`;
  const osSel = document.getElementById("sys-osmode");
  if (osSel && sysMode.override) {
    osSel.value = sysMode.override;
  }
}

async function init() {
  const [status, layout, profile] = await Promise.all([
    api("/api/status"),
    api("/api/layout"),
    api("/api/profile").catch(() => null),
  ]);
  layoutData = layout;

  renderSystemModePill(status.system_mode);
  renderBatteryPill(status.battery, status.connection_mode);

  const sb = document.getElementById("status-bar");
  const sIcon = document.getElementById("status-icon");
  const sText = document.getElementById("status-text");
  const connText = status.connection_label || "未连接";
  if (status.accessible && !status.mock_mode) {
    sb.className = "status-pill is-ok";
    sIcon.innerHTML = SVG_OK;
    sText.textContent = `${connText} (${status.vendor_hidraw})`;
  } else {
    sb.className = "status-pill is-warn";
    sIcon.innerHTML = SVG_WARN;
    sText.textContent = status.connected ? `${connText} · 预览模式（hidraw 需授权）` : "预览模式（未接入硬件）";
  }

  const linuxGuide = document.getElementById("linux-guide");
  if (linuxGuide) {
    const hostOs = status.system_mode && status.system_mode.host_os;
    linuxGuide.hidden = Boolean(hostOs && hostOs !== "Linux");
  }
  document.getElementById("linux-guide-text").innerHTML =
    `Linux 权限与 Fn 修复：运行 <code>sudo bash scripts/install_linux_rules.sh</code> ` +
    `（当前 <code>hid_apple fnmode=${status.hid_apple_fnmode ?? "未加载"}</code>）。`;

  const modeSel = document.getElementById("light-mode");
  for (const m of layout.light_modes) {
    if (m.id === 20) continue;
    const opt = document.createElement("option");
    opt.value = m.id;
    opt.textContent = `${m.id}. ${m.name}`;
    modeSel.appendChild(opt);
  }
  modeSel.value = layout.device.light_defaults.mode;

  const debSel = document.getElementById("sys-debounce");
  for (const d of layout.debounce_tiers) {
    const opt = document.createElement("option");
    opt.value = d.level;
    opt.textContent = `档位 ${d.level}：${d.summary}`;
    debSel.appendChild(opt);
  }
  debSel.value = 2;

  const tgtSel = document.getElementById("remap-target");
  for (const item of [...layout.keycodes, ...layout.consumer_codes, ...layout.mouse_actions, "DISABLE", "DEFAULT"]) {
    const opt = document.createElement("option");
    opt.value = item;
    opt.textContent = item;
    tgtSel.appendChild(opt);
  }

  if (profile && profile.lighting) {
    applyLightingControls(profile.lighting);
  }
  syncLightUiState();
  renderMacroBuilder();
}

const tabButtons = Array.from(document.querySelectorAll(".seg-btn"));
tabButtons.forEach((btn, idx) => {
  btn.onclick = () => switchTab(btn.dataset.tab);
  btn.onkeydown = (e) => {
    let targetIdx = null;
    if (e.key === "ArrowRight") targetIdx = (idx + 1) % tabButtons.length;
    else if (e.key === "ArrowLeft") targetIdx = (idx - 1 + tabButtons.length) % tabButtons.length;
    else if (e.key === "Home") targetIdx = 0;
    else if (e.key === "End") targetIdx = tabButtons.length - 1;
    if (targetIdx !== null) {
      e.preventDefault();
      tabButtons[targetIdx].focus();
      switchTab(tabButtons[targetIdx].dataset.tab);
    }
  };
});

document.getElementById("feedback-close").onclick = () => {
  document.getElementById("feedback-banner").hidden = true;
};

let lightDebounceTimer = null;
let lightSyncInFlight = false;
let lightSyncPending = false;
let lightPendingSilent = true;

async function sendLightUpdate({ silent = false } = {}) {
  if (lightSyncInFlight) {
    lightSyncPending = true;
    lightPendingSilent = lightPendingSilent && silent;
    return;
  }
  lightSyncInFlight = true;
  try {
    const modeVal = Number(document.getElementById("light-mode").value);
    const res = await api("/api/light", "POST", {
      enabled: lightEnabled,
      mode: lightEnabled ? modeVal : 0,
      brightness: Number(document.getElementById("light-brightness").value),
      speed: Number(document.getElementById("light-speed").value),
      direction: Number(document.getElementById("light-direction").value),
      color: hexToRgb(document.getElementById("light-color").value),
      rainbow: document.getElementById("light-rainbow").checked,
    });
    if (!res.ok || res.mode !== "hardware") {
      formatWriteResult(lightEnabled ? "灯效更新" : "关闭背光", res);
    } else {
      formatWriteResult(lightEnabled ? (silent ? "灯效实时同步" : "灯效更新") : "关闭背光", res);
    }
  } catch (err) {
    showFeedback(`灯效同步失败：${err.message}`, "error");
  } finally {
    lightSyncInFlight = false;
    if (lightSyncPending) {
      const nextSilent = lightPendingSilent;
      lightSyncPending = false;
      lightPendingSilent = true;
      await sendLightUpdate({ silent: nextSilent });
    }
  }
}

function scheduleLightHotReload(delayMs = 120) {
  if (!lightEnabled) return;
  if (lightDebounceTimer) {
    clearTimeout(lightDebounceTimer);
    lightDebounceTimer = null;
  }
  if (delayMs <= 0) {
    void sendLightUpdate({ silent: true });
    return;
  }
  lightDebounceTimer = setTimeout(() => {
    lightDebounceTimer = null;
    void sendLightUpdate({ silent: true });
  }, delayMs);
}

document.querySelectorAll(".swatch:not(.perkey-swatch)").forEach((sw) => {
  sw.onclick = () => {
    document.getElementById("light-color").value = sw.dataset.color;
    renderKeyboard();
    scheduleLightHotReload(0);
  };
});
document.querySelectorAll(".perkey-swatch").forEach((sw) => {
  sw.onclick = () => {
    document.getElementById("perkey-color").value = sw.dataset.color;
  };
});

document.getElementById("light-mode").onchange = () => {
  renderKeyboard();
  scheduleLightHotReload(0);
};
document.getElementById("light-color").oninput = () => {
  renderKeyboard();
  scheduleLightHotReload(120);
};
document.getElementById("light-color").onchange = () => scheduleLightHotReload(0);
document.getElementById("light-rainbow").onchange = () => {
  renderKeyboard();
  scheduleLightHotReload(0);
};
document.getElementById("light-brightness").oninput = (e) => {
  document.getElementById("val-brightness").textContent = e.target.value;
  renderKeyboard();
  scheduleLightHotReload(120);
};
document.getElementById("light-brightness").onchange = () => scheduleLightHotReload(0);
document.getElementById("light-speed").oninput = (e) => {
  document.getElementById("val-speed").textContent = e.target.value;
  scheduleLightHotReload(120);
};
document.getElementById("light-speed").onchange = () => scheduleLightHotReload(0);
document.getElementById("light-direction").onchange = () => scheduleLightHotReload(0);

document.getElementById("light-enabled").onchange = async (e) => {
  if (lightDebounceTimer) {
    clearTimeout(lightDebounceTimer);
    lightDebounceTimer = null;
  }
  lightEnabled = e.target.checked;
  syncLightUiState();
  await sendLightUpdate({ silent: false });
};

document.getElementById("btn-apply-light").onclick = async () => {
  if (lightDebounceTimer) {
    clearTimeout(lightDebounceTimer);
    lightDebounceTimer = null;
  }
  await sendLightUpdate({ silent: false });
};

document.getElementById("btn-perkey-fill").onclick = () => {
  const rgb = hexToRgb(document.getElementById("perkey-color").value);
  for (const k of layoutData.keys) perKeyColors[k.key_index] = rgb;
  renderKeyboard();
  showFeedback("已填充全部 82 个按键预览，点击“写入单键灯色”生效。");
};
document.getElementById("btn-perkey-clear").onclick = () => {
  for (const k of layoutData.keys) perKeyColors[k.key_index] = [0, 0, 0];
  renderKeyboard();
  showFeedback("已清空全部按键预览，点击“写入单键灯色”生效。");
};
document.getElementById("btn-apply-perkey").onclick = async () => {
  formatWriteResult("单键灯色写入", await api("/api/per-key", "POST", { colors: perKeyColors }));
};

document.getElementById("remap-layer").onchange = () => {
  const layer = document.getElementById("remap-layer").value;
  document.getElementById("staged-count").textContent =
    `当前层已暂存 ${Object.keys(stagedKeymap[layer]).length} 项`;
  updateStageHeader();
  renderKeyboard();
};
document.getElementById("btn-stage-remap").onclick = () => {
  if (!selectedKey) return showFeedback("请先在上方键盘图中点击一个按键。", "error");
  const layer = document.getElementById("remap-layer").value;
  if (layer === "fn" && selectedKey.fnlayer_disable) {
    return showFeedback(`${selectedKey.desc} 禁止在 Fn 层修改。`, "error");
  }
  const custom = document.getElementById("remap-custom").value.trim();
  const target = custom || document.getElementById("remap-target").value;
  stagedKeymap[layer][selectedKey.key_index] = target;
  document.getElementById("staged-count").textContent =
    `当前层已暂存 ${Object.keys(stagedKeymap[layer]).length} 项`;
  renderKeyboard();
  showFeedback(`已暂存 ${layer === "fn" ? "Fn 层" : "基础层"}：${selectedKey.desc} → ${target}`);
};
document.getElementById("btn-clear-remap").onclick = () => {
  const layer = document.getElementById("remap-layer").value;
  stagedKeymap[layer] = {};
  document.getElementById("staged-count").textContent = "当前层已暂存 0 项";
  renderKeyboard();
  showFeedback(`已清空 ${layer === "fn" ? "Fn 层" : "基础层"} 暂存。`);
};
document.getElementById("btn-apply-keymap").onclick = async () => {
  const layer = document.getElementById("remap-layer").value;
  formatWriteResult("按键映射写入", await api("/api/keymap", "POST", { layer, mappings: stagedKeymap[layer] }));
};

document.getElementById("btn-add-macro-step").onclick = () => {
  macroSteps.push({ type: "key", code: 4, pressed: true, delay_ms: 20 }, { type: "key", code: 4, pressed: false, delay_ms: 20 });
  renderMacroBuilder();
};
document.getElementById("btn-add-single-step").onclick = () => {
  macroSteps.push({ type: "key", code: 4, pressed: true, delay_ms: 20 });
  renderMacroBuilder();
};
document.getElementById("macro-json").onchange = () => {
  try {
    const parsed = JSON.parse(document.getElementById("macro-json").value);
    if (Array.isArray(parsed)) {
      macroSteps = parsed;
      renderMacroBuilder();
    }
  } catch {
    showFeedback("宏 JSON 格式无效，请检查语法。", "error");
  }
};
document.getElementById("btn-apply-macro").onclick = async () => {
  formatWriteResult("宏写入", await api("/api/macro", "POST", {
    macro_id: Number(document.getElementById("macro-id").value),
    steps: macroSteps,
  }));
};

document.getElementById("btn-apply-settings").onclick = async () => {
  const res = await api("/api/settings", "POST", {
    debounce: Number(document.getElementById("sys-debounce").value),
    sleep_minutes: Number(document.getElementById("sys-sleep").value),
    win_lock: document.getElementById("sys-winlock").checked,
    os_mode: document.getElementById("sys-osmode").value,
  });
  if (res.system_mode) {
    renderSystemModePill(res.system_mode);
    renderKeyboard();
  }
  formatWriteResult("系统设置保存", res);
};

document.getElementById("sys-osmode").onchange = async () => {
  const res = await api("/api/settings", "POST", {
    debounce: Number(document.getElementById("sys-debounce").value),
    sleep_minutes: Number(document.getElementById("sys-sleep").value),
    win_lock: document.getElementById("sys-winlock").checked,
    os_mode: document.getElementById("sys-osmode").value,
  });
  if (res.system_mode) {
    renderSystemModePill(res.system_mode);
    renderKeyboard();
  }
};

document.getElementById("btn-export-profile").onclick = async (e) => {
  if (!isTauriApp()) return;
  e.preventDefault();
  try {
    const profile = await api("/api/profile");
    const blob = new Blob([JSON.stringify(profile, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "betop84-profile.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showFeedback("已导出配置文件 betop84-profile.json");
  } catch (err) {
    showFeedback(`导出失败：${err.message}`, "error");
  }
};

document.getElementById("btn-import-profile").onclick = () => {
  document.getElementById("import-file").click();
};
document.getElementById("import-file").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const profile = JSON.parse(await file.text());
    formatWriteResult("配置导入", await api("/api/profile/import", "POST", profile));
  } catch (err) {
    showFeedback(`导入失败：${err.message}`, "error");
  }
};

document.getElementById("btn-reset-light").onclick = async () => {
  if (!window.confirm("确定要恢复出厂默认灯效参数吗？")) return;
  if (lightDebounceTimer) {
    clearTimeout(lightDebounceTimer);
    lightDebounceTimer = null;
  }
  lightEnabled = true;
  const res = await api("/api/reset", "POST", {});
  if (res.lighting) applyLightingControls(res.lighting);
  syncLightUiState();
  formatWriteResult("恢复默认灯效", res);
};

document.getElementById("btn-copy-udev").onclick = async () => {
  const cmd = "sudo bash scripts/install_linux_rules.sh";
  try {
    await navigator.clipboard.writeText(cmd);
    showFeedback(`已复制命令：${cmd}`);
  } catch {
    showFeedback(`请手动运行：${cmd}`);
  }
};

document.getElementById("battery-pill").onclick = async () => {
  const bat = await api("/api/battery?refresh=1");
  renderBatteryPill(bat, lastConnectionMode);
  if (bat.available) {
    showFeedback(`当前键盘电量：${bat.level}%${bat.charging ? "（充电中）" : ""}`, "ok", bat);
  } else {
    showFeedback(`暂无法读取电量：${bat.reason || "请确认 2.4G 已连接"}`, "error", bat);
  }
};

setInterval(async () => {
  if (document.hidden) return;
  try {
    const bat = await api("/api/battery");
    renderBatteryPill(bat, lastConnectionMode);
  } catch {
    // Ignore transient polling errors
  }
}, 30000);

init();
