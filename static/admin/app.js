const state = {
  items: [],
  selectedId: null,
  logs: {
    limit: Number(localStorage.getItem("ocsLogPageSize") || 10),
    offset: 0,
    total: 0,
  },
  providers: [],
  activeProvider: "",
  ollamaPreset: null,
};

const $ = (id) => document.getElementById(id);

function headers() {
  return { "Content-Type": "application/json" };
}

function textOptions(options) {
  if (Array.isArray(options)) return options.join("\n");
  return options || "";
}

function displayType(type) {
  const labels = {
    single: "单选",
    multiple: "多选",
    judgement: "判断",
    blank: "填空/补全",
    completion: "填空/补全",
    fill: "填空/补全",
    short: "简答",
    essay: "简答",
    unknown: "未知",
  };
  return labels[type] || type || "未知";
}

function editableType(type) {
  if (type === "completion" || type === "fill") return "blank";
  if (type === "essay") return "short";
  return type || "unknown";
}

async function loadQuestions() {
  const params = new URLSearchParams({
    q: $("search").value.trim(),
    question_type: $("type").value,
    limit: "100",
    offset: "0",
  });
  const res = await fetch(`/api/admin/questions?${params}`, { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  state.items = data.items;
  renderList();
  if (state.items.length && !state.selectedId) selectItem(state.items[0].id);
}

async function loadStats() {
  const res = await fetch("/api/admin/stats", { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  const stats = await res.json();
  $("stats").innerHTML = [
    ["总题数", stats.total],
    ["人工确认", stats.verified],
    ["AI题目", stats.ai],
    ["手动题目", stats.manual],
    ["缓存命中", stats.hit_count],
    ["低置信度", stats.low_confidence],
    ["AI失败", `${stats.ai_failures}/${stats.ai_calls}`],
  ]
    .map(([label, value]) => `<div class="stat"><strong>${value}</strong><span>${label}</span></div>`)
    .join("");
}

async function loadAiConfig() {
  const res = await fetch("/api/admin/ai-config", { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  const config = await res.json();
  const providers = config.providers || {};
  state.providers = providers.providers || [];
  state.activeProvider = providers.active || "";
  state.ollamaPreset = providers.ollama_preset || null;
  $("aiConfigMeta").textContent = config.has_api_key
    ? `当前：${config.model} · ${config.wire_api} · Key ${config.api_key_masked}`
    : `当前：${config.model} · ${config.wire_api} · 未配置 Key`;
  renderProviders();
  const active = state.providers.find((provider) => provider.name === state.activeProvider);
  fillAiForm(active || {
    name: state.activeProvider || "默认服务商",
    wire_api: config.wire_api,
    base_url: config.base_url,
    model: config.model,
    reasoning_effort: config.reasoning_effort,
    store: config.store,
    timeout_seconds: config.timeout_seconds,
  });
}

async function saveAiConfig() {
  const payload = readAiForm();
  const res = await fetch("/api/admin/ai-config", {
    method: "PUT",
    headers: headers(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await res.text());
  const config = await res.json();
  $("aiApiKey").value = "";
  $("aiConfigMeta").textContent = config.has_api_key
    ? `已生效 · 当前 Key：${config.api_key_masked}`
    : "已生效 · 当前未配置 API Key";
  await loadAiConfig();
}

async function saveProvider(event) {
  event.preventDefault();
  const res = await fetch("/api/admin/ai-providers", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify(readAiForm()),
  });
  if (!res.ok) throw new Error(await res.text());
  $("aiApiKey").value = "";
  await loadAiConfig();
}

async function deleteCurrentProvider() {
  const name = $("aiProviderName").value.trim();
  if (!name || !confirm(`确定删除服务商 ${name}？`)) return;
  const res = await fetch(`/api/admin/ai-providers/${encodeURIComponent(name)}`, {
    method: "DELETE",
    headers: headers(),
  });
  if (!res.ok) throw new Error(await res.text());
  await loadAiConfig();
}

async function activateCurrentProvider() {
  const name = $("aiProviderName").value.trim();
  if (!name) {
    alert("请先选择或填写服务商名称");
    return;
  }
  const res = await fetch(`/api/admin/ai-providers/${encodeURIComponent(name)}/activate`, {
    method: "POST",
    headers: headers(),
  });
  if (!res.ok) throw new Error(await res.text());
  const result = await res.json();
  $("aiConfigMeta").textContent = `已启用：${result.provider.name}`;
  await loadAiConfig();
}

function readAiForm() {
  return {
    name: $("aiProviderName").value.trim(),
    wire_api: $("aiWireApi").value,
    base_url: $("aiBaseUrl").value.trim(),
    api_key: $("aiApiKey").value.trim(),
    model: $("aiModel").value.trim(),
    reasoning_effort: $("aiReasoningEffort").value,
    store: $("aiStore").checked,
    timeout_seconds: Number($("aiTimeout").value || 60),
  };
}

function fillAiForm(provider) {
  $("aiProviderName").value = provider?.name || "";
  $("aiWireApi").value = provider?.wire_api || "responses";
  $("aiBaseUrl").value = provider?.base_url || "";
  $("aiModel").value = provider?.model || "";
  $("aiReasoningEffort").value = provider?.reasoning_effort || "medium";
  $("aiStore").checked = Boolean(provider?.store);
  $("aiTimeout").value = provider?.timeout_seconds || 60;
  $("aiApiKey").value = "";
  $("aiModelSelect").hidden = true;
  $("aiModelSelect").innerHTML = "";
}

function renderProviders() {
  const list = $("providerList");
  list.innerHTML = state.providers.length
    ? state.providers
        .map(
          (provider) => `
          <button class="provider-card${provider.name === state.activeProvider ? " active" : ""}" type="button" data-provider="${escapeHtml(provider.name)}">
            <strong>${escapeHtml(provider.name)}</strong>
            <span class="item-meta">${escapeHtml(provider.model || "-")} · ${escapeHtml(provider.wire_api || "-")}</span>
            <span class="item-meta">${escapeHtml(provider.base_url || "-")}</span>
          </button>
        `,
        )
        .join("")
    : '<div class="item-meta">暂无服务商</div>';
  list.querySelectorAll("[data-provider]").forEach((button) => {
    button.addEventListener("click", () => {
      const provider = state.providers.find((item) => item.name === button.dataset.provider);
      fillAiForm(provider);
    });
  });
}

function openAiConfig() {
  $("aiConfigModal").hidden = false;
  loadAiConfig().catch(alert);
}

function closeAiConfig() {
  $("aiConfigModal").hidden = true;
}

function newProvider() {
  fillAiForm({
    name: "",
    wire_api: "responses",
    base_url: "",
    model: "",
    reasoning_effort: "medium",
    store: false,
    timeout_seconds: 60,
  });
  $("aiProviderName").focus();
}

function applyOllamaPreset() {
  fillAiForm(state.ollamaPreset || {
    name: "Ollama 本地 qwen3.5:9b",
    wire_api: "ollama_chat",
    base_url: "http://localhost:11434/api/chat",
    api_key: "ollama",
    model: "qwen3.5:9b",
    reasoning_effort: "medium",
    store: false,
    timeout_seconds: 180,
  });
  $("aiApiKey").value = "ollama";
}

async function testAiConfig() {
  $("aiConfigMeta").textContent = "正在测试连接...";
  const res = await fetch("/api/admin/ai-config/test", {
    method: "POST",
    headers: headers(),
  });
  if (!res.ok) throw new Error(await res.text());
  const result = await res.json();
  $("aiConfigMeta").textContent = result.ok
    ? `测试成功：${result.provider} / ${result.model} / 答案 ${result.answer} / ${result.elapsed_seconds}s`
    : `测试失败：${result.error} / ${result.elapsed_seconds || 0}s`;
  await loadLogs();
}

async function fetchModels() {
  $("aiConfigMeta").textContent = "正在获取模型列表...";
  const payload = {
    name: $("aiProviderName").value.trim(),
    wire_api: $("aiWireApi").value,
    base_url: $("aiBaseUrl").value.trim(),
    api_key: $("aiApiKey").value.trim(),
    timeout_seconds: Number($("aiTimeout").value || 30),
  };
  const res = await fetch("/api/admin/ai-config/models", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await res.text());
  const result = await res.json();
  if (!result.ok) {
    $("aiConfigMeta").textContent = `获取失败：${result.error}`;
    return;
  }
  const select = $("aiModelSelect");
  select.innerHTML = [
    '<option value="">选择模型...</option>',
    ...result.models.map((model) => `<option value="${escapeHtml(model)}">${escapeHtml(model)}</option>`),
  ].join("");
  select.hidden = result.models.length === 0;
  if (result.models.length === 1) {
    $("aiModel").value = result.models[0];
    select.value = result.models[0];
  }
  $("aiConfigMeta").textContent = `已获取 ${result.models.length} 个模型，可从下拉框直接选择`;
}

function chooseFetchedModel() {
  const model = $("aiModelSelect").value;
  if (model) {
    $("aiModel").value = model;
  }
}

async function loadLogs() {
  const params = new URLSearchParams({
    limit: String(state.logs.limit),
    offset: String(state.logs.offset),
  });
  const res = await fetch(`/api/admin/logs?${params}`, { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  state.logs.total = data.total || 0;
  state.logs.limit = data.limit || state.logs.limit;
  state.logs.offset = data.offset || 0;
  $("logs").innerHTML = data.items.length
    ? data.items
        .map(
          (log) => `
          <div class="log-row">
            <strong>${log.success ? "成功" : "失败"}</strong>
            <span>${escapeHtml(log.provider || "-")}</span>
            <span>${escapeHtml(log.question_title || "")}</span>
            <span>${log.duration_ms || 0} ms</span>
            <span>${escapeHtml(log.created_at || "")}</span>
          </div>
        `,
        )
        .join("")
    : '<div class="item-meta">暂无调用日志</div>';
  renderLogPager();
}

function renderLogPager() {
  const total = state.logs.total;
  const limit = state.logs.limit;
  const currentPage = total ? Math.floor(state.logs.offset / limit) + 1 : 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  $("logPageSize").value = String(limit);
  $("logPageInfo").textContent = `第 ${currentPage} / ${totalPages} 页，共 ${total} 条`;
  $("prevLogs").disabled = state.logs.offset <= 0;
  $("nextLogs").disabled = state.logs.offset + limit >= total;
}

async function changeLogPageSize() {
  state.logs.limit = Number($("logPageSize").value);
  state.logs.offset = 0;
  localStorage.setItem("ocsLogPageSize", String(state.logs.limit));
  await loadLogs();
}

async function prevLogPage() {
  state.logs.offset = Math.max(0, state.logs.offset - state.logs.limit);
  await loadLogs();
}

async function nextLogPage() {
  if (state.logs.offset + state.logs.limit < state.logs.total) {
    state.logs.offset += state.logs.limit;
    await loadLogs();
  }
}

function renderList() {
  const list = $("list");
  list.innerHTML = "";
  if (!state.items.length) {
    list.innerHTML = '<div class="item"><div class="item-title">暂无题目</div><div class="item-meta">OCS 搜题后会自动写入缓存，也可以手动新增</div></div>';
    return;
  }
  for (const item of state.items) {
    const btn = document.createElement("button");
    btn.className = `item${item.id === state.selectedId ? " active" : ""}`;
    btn.type = "button";
    btn.innerHTML = `
      <div class="item-title">${escapeHtml(item.title)}</div>
      <div class="item-meta">${displayType(item.question_type)} · ${item.source} · 命中 ${item.hit_count || 0} 次</div>
      <div class="item-meta">答案：${escapeHtml(item.answer)}</div>
    `;
    btn.addEventListener("click", () => selectItem(item.id));
    list.appendChild(btn);
  }
}

function selectItem(id) {
  const item = state.items.find((x) => x.id === id);
  if (!item) return;
  state.selectedId = id;
  $("qid").value = item.id;
  $("title").value = item.title || "";
  $("questionType").value = editableType(item.question_type);
  $("options").value = textOptions(item.options);
  $("answer").value = item.answer || "";
  $("analysis").value = item.analysis || "";
  $("verified").checked = Boolean(item.verified);
  $("meta").textContent = `${item.provider || "-"} / ${item.model || "-"} / confidence ${item.confidence || 0}`;
  renderList();
}

async function saveCurrent(event) {
  event.preventDefault();
  const id = $("qid").value;
  const url = id ? `/api/admin/questions/${id}` : "/api/admin/questions";
  const res = await fetch(url, {
    method: id ? "PUT" : "POST",
    headers: headers(),
    body: JSON.stringify({
      title: $("title").value.trim(),
      question_type: $("questionType").value,
      options: $("options").value.trim(),
      answer: $("answer").value.trim(),
      analysis: $("analysis").value.trim(),
      verified: $("verified").checked,
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  const saved = await res.json();
  state.selectedId = saved.id;
  await refreshAll();
}

async function deleteCurrent() {
  const id = $("qid").value;
  if (!id || !confirm("确定删除这条题目？")) return;
  const res = await fetch(`/api/admin/questions/${id}`, { method: "DELETE", headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  state.selectedId = null;
  $("detail").reset();
  await refreshAll();
}

function newQuestion() {
  state.selectedId = null;
  $("detail").reset();
  $("qid").value = "";
  $("questionType").value = "single";
  $("verified").checked = true;
  $("meta").textContent = "新增题目";
  renderList();
}

async function exportJson() {
  const res = await fetch("/api/admin/export", { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  download("ocs-ai-bank-export.json", JSON.stringify(data, null, 2), "application/json");
}

async function exportCsv() {
  const res = await fetch("/api/admin/export.csv", { headers: headers() });
  if (!res.ok) throw new Error(await res.text());
  download("ocs-ai-bank-export.csv", await res.text(), "text/csv");
}

async function importJson(file) {
  if (!file) return;
  const text = await file.text();
  const data = JSON.parse(text);
  const payload = Array.isArray(data) ? { items: data } : data;
  const res = await fetch("/api/admin/import", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await res.text());
  const result = await res.json();
  alert(`已导入 ${result.imported} 条`);
  await refreshAll();
}

function download(filename, content, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

async function refreshAll() {
  await loadStats();
  await loadQuestions();
  await loadLogs();
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

$("reload").addEventListener("click", () => refreshAll().catch(alert));
$("openAiConfig").addEventListener("click", openAiConfig);
$("closeAiConfig").addEventListener("click", closeAiConfig);
$("closeAiConfigBackdrop").addEventListener("click", closeAiConfig);
$("newProvider").addEventListener("click", newProvider);
$("applyOllamaPreset").addEventListener("click", applyOllamaPreset);
$("saveAiConfig").addEventListener("click", () => saveAiConfig().catch(alert));
$("fetchModels").addEventListener("click", () => fetchModels().catch(alert));
$("aiModelSelect").addEventListener("change", chooseFetchedModel);
$("providerForm").addEventListener("submit", (event) => saveProvider(event).catch(alert));
$("activateProvider").addEventListener("click", () => activateCurrentProvider().catch(alert));
$("deleteProvider").addEventListener("click", () => deleteCurrentProvider().catch(alert));
$("testAiConfig").addEventListener("click", () => testAiConfig().catch(alert));
$("newBtn").addEventListener("click", newQuestion);
$("exportJson").addEventListener("click", () => exportJson().catch(alert));
$("exportCsv").addEventListener("click", () => exportCsv().catch(alert));
$("importFile").addEventListener("change", (event) => importJson(event.target.files[0]).catch(alert));
$("reloadLogs").addEventListener("click", () => loadLogs().catch(alert));
$("logPageSize").addEventListener("change", () => changeLogPageSize().catch(alert));
$("prevLogs").addEventListener("click", () => prevLogPage().catch(alert));
$("nextLogs").addEventListener("click", () => nextLogPage().catch(alert));
$("search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") refreshAll().catch(alert);
});
$("type").addEventListener("change", () => refreshAll().catch(alert));
$("detail").addEventListener("submit", (event) => saveCurrent(event).catch(alert));
$("deleteBtn").addEventListener("click", () => deleteCurrent().catch(alert));

refreshAll().catch(alert);
