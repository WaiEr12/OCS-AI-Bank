const state = {
  items: [],
  selectedId: null,
  selectedIds: new Set(),
  questions: {
    limit: Number(localStorage.getItem("ocsQuestionPageSize") || 50),
    offset: 0,
    total: 0,
  },
  logs: {
    limit: Number(localStorage.getItem("ocsLogPageSize") || 10),
    offset: 0,
    total: 0,
  },
  providers: [],
  activeProvider: "",
  ollamaPreset: null,
  enableFailover: false,
  adminToken: localStorage.getItem("ocsAdminToken") || "",
};

const subjectState = {
  subjects: [],
  unmapped: [],
  selectedSubjectId: null,
};

const $ = (id) => document.getElementById(id);

function showToast(message, type = "info") {
  const container = $("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3200);
}

function handleError(err) {
  const msg = err instanceof Error ? err.message : String(err || "操作失败");
  showToast(msg, "error");
}

function headers(includeJson = true) {
  const h = {};
  if (includeJson) {
    h["Content-Type"] = "application/json";
  }
  if (state.adminToken) {
    h["Authorization"] = `Bearer ${state.adminToken}`;
  }
  return h;
}

async function parseErrorMessage(res) {
  const raw = await res.text();
  if (!raw) return `请求失败 (${res.status})`;
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.detail === "string") return parsed.detail;
    if (parsed && typeof parsed.msg === "string") return parsed.msg;
  } catch {
    // ignore
  }
  return raw;
}

async function apiFetch(url, options = {}) {
  const includeJson = options.body !== undefined;
  const mergedHeaders = { ...headers(includeJson), ...(options.headers || {}) };
  const res = await fetch(url, { ...options, headers: mergedHeaders });
  if (res.status === 401) {
    openTokenModal();
    throw new Error("需要有效的管理员令牌（ADMIN_TOKEN）");
  }
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res));
  }
  return res;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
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

// ==== 令牌弹窗 ====

function openTokenModal() {
  $("adminTokenInput").value = state.adminToken;
  $("tokenModal").hidden = false;
  $("adminTokenInput").focus();
}

function closeTokenModal() {
  $("tokenModal").hidden = true;
}

async function saveAdminToken(event) {
  event.preventDefault();
  state.adminToken = $("adminTokenInput").value.trim();
  if (state.adminToken) {
    localStorage.setItem("ocsAdminToken", state.adminToken);
  } else {
    localStorage.removeItem("ocsAdminToken");
  }
  closeTokenModal();
  await initApp();
  showToast("令牌已更新", "success");
}

async function clearAdminToken() {
  state.adminToken = "";
  localStorage.removeItem("ocsAdminToken");
  $("adminTokenInput").value = "";
  closeTokenModal();
  showToast("已清除本地令牌", "info");
}

// ==== 科目下拉同步 ====

function populateSubjectSelects() {
  const subjects = subjectState.subjects;

  const filterSelect = $("subjectFilter");
  const prevFilter = filterSelect.value;
  filterSelect.innerHTML = [
    '<option value="">全部科目</option>',
    '<option value="0">未分类</option>',
    ...subjects.map(
      (s) =>
        `<option value="${s.id}">${escapeHtml(s.icon || "📚")} ${escapeHtml(s.name)} (${s.actual_count || 0})</option>`,
    ),
  ].join("");
  filterSelect.value = prevFilter;

  const detailSelect = $("questionSubject");
  const prevDetail = detailSelect.value;
  detailSelect.innerHTML = [
    '<option value="">未分类</option>',
    ...subjects.map(
      (s) => `<option value="${s.id}">${escapeHtml(s.icon || "📚")} ${escapeHtml(s.name)}</option>`,
    ),
  ].join("");
  detailSelect.value = prevDetail;

  const batchSelect = $("batchTargetSubject");
  const prevBatch = batchSelect.value;
  batchSelect.innerHTML = [
    '<option value="0">移至：未分类</option>',
    ...subjects.map(
      (s) => `<option value="${s.id}">移至：${escapeHtml(s.icon || "📚")} ${escapeHtml(s.name)}</option>`,
    ),
  ].join("");
  batchSelect.value = prevBatch || "0";
}

// ==== 题库加载与渲染 ====

async function loadQuestions() {
  const params = new URLSearchParams({
    q: $("search").value.trim(),
    question_type: $("type").value,
    limit: String(state.questions.limit),
    offset: String(state.questions.offset),
  });
  const subjectFilter = $("subjectFilter").value;
  if (subjectFilter !== "") {
    params.set("subject_id", subjectFilter);
  }
  const verifiedFilter = $("verifiedFilter").value;
  if (verifiedFilter !== "") {
    params.set("verified", verifiedFilter);
  }

  const res = await apiFetch(`/api/admin/questions?${params}`);
  const data = await res.json();
  state.items = data.items || [];
  state.questions.total = data.total ?? state.items.length;
  state.questions.limit = data.limit ?? state.questions.limit;
  state.questions.offset = data.offset ?? state.questions.offset;

  // 若当前页被删空且不是第一页，自动回退一页
  if (state.items.length === 0 && state.questions.offset > 0 && state.questions.total > 0) {
    state.questions.offset = Math.max(0, state.questions.offset - state.questions.limit);
    return loadQuestions();
  }

  renderQuestionPager();
  renderList();

  if (state.items.length) {
    const stillVisible = state.items.find((x) => x.id === state.selectedId);
    if (stillVisible) {
      selectItem(stillVisible.id, false);
    } else if (!state.selectedId) {
      selectItem(state.items[0].id, false);
    }
  }
}

function renderQuestionPager() {
  const total = state.questions.total;
  const limit = state.questions.limit;
  const currentPage = total ? Math.floor(state.questions.offset / limit) + 1 : 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  $("questionPageSize").value = String(limit);
  $("questionPageInfo").textContent = `第 ${currentPage}/${totalPages} 页 · 共 ${total} 题`;
  $("prevQuestions").disabled = state.questions.offset <= 0;
  $("nextQuestions").disabled = state.questions.offset + limit >= total;
}

function updateBatchBar() {
  const count = state.selectedIds.size;
  $("batchBar").hidden = count === 0;
  $("batchSelectedCount").textContent = `已选 ${count} 题`;
  const allVisibleSelected =
    state.items.length > 0 && state.items.every((item) => state.selectedIds.has(item.id));
  $("selectAllQuestions").checked = allVisibleSelected;
}

async function loadStats() {
  const res = await apiFetch("/api/admin/stats");
  const stats = await res.json();
  $("stats").innerHTML = [
    ["总题数", stats.total],
    ["已分类", `${stats.classified ?? 0}/${stats.total}`],
    ["人工确认", stats.verified],
    ["AI题目", stats.ai],
    ["缓存命中", stats.hit_count],
    ["低置信度", stats.low_confidence],
    ["AI失败", `${stats.ai_failures}/${stats.ai_calls}`],
  ]
    .map(([label, value]) => `<div class="stat"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></div>`)
    .join("");
}

function renderList() {
  const list = $("list");
  list.innerHTML = "";
  if (!state.items.length) {
    list.innerHTML =
      '<div class="empty-state"><div class="item-title">暂无匹配题目</div><p class="item-meta">调整筛选条件，或等待 OCS 搜题写入 / 手动新增</p></div>';
    updateBatchBar();
    return;
  }

  for (const item of state.items) {
    const row = document.createElement("div");
    row.className = `item-row${item.id === state.selectedId ? " active" : ""}`;

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "item-check";
    checkbox.checked = state.selectedIds.has(item.id);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) {
        state.selectedIds.add(item.id);
      } else {
        state.selectedIds.delete(item.id);
      }
      updateBatchBar();
    });

    const btn = document.createElement("button");
    btn.className = "item-body";
    btn.type = "button";

    const subjectBadge = item.subject_name
      ? `<span class="pill pill-subject" style="border-color:${escapeHtml(item.subject_color || "#0f766e")}">${escapeHtml(item.subject_icon || "📚")} ${escapeHtml(item.subject_name)}</span>`
      : '<span class="pill">未分类</span>';
    const verifiedBadge = item.verified ? '<span class="pill pill-verified">已确认</span>' : "";

    btn.innerHTML = `
      <div class="item-title">${escapeHtml(item.title)}</div>
      <div class="item-tags">
        ${subjectBadge}
        ${verifiedBadge}
        <span class="pill">${escapeHtml(displayType(item.question_type))}</span>
        <span class="item-meta">${escapeHtml(item.source || "-")} · 命中 ${item.hit_count || 0} 次</span>
      </div>
      <div class="item-meta item-answer">答案：${escapeHtml(item.answer)}</div>
    `;
    btn.addEventListener("click", () => selectItem(item.id));

    row.appendChild(checkbox);
    row.appendChild(btn);
    list.appendChild(row);
  }
  updateBatchBar();
}

function selectItem(id, rerender = true) {
  const item = state.items.find((x) => x.id === id);
  if (!item) return;
  state.selectedId = id;
  $("qid").value = item.id;
  $("title").value = item.title || "";
  $("questionType").value = editableType(item.question_type);
  $("questionSubject").value = item.subject_id ? String(item.subject_id) : "";
  $("options").value = textOptions(item.options);
  $("answer").value = item.answer || "";
  $("analysis").value = item.analysis || "";
  $("verified").checked = Boolean(item.verified);

  const metaParts = [
    `ID #${item.id}`,
    `${item.provider || "-"} / ${item.model || "-"}`,
    `置信度 ${Number(item.confidence || 0).toFixed(2)}`,
  ];
  if (item.ai_detected_subject) {
    metaParts.push(
      `AI识别科目: ${item.ai_detected_subject} (${Math.round(Number(item.subject_confidence || 0) * 100)}%)`,
    );
  }
  $("meta").textContent = metaParts.join(" · ");

  if (rerender) {
    renderList();
  }
}

async function saveCurrent(event) {
  event.preventDefault();
  const id = $("qid").value;
  const title = $("title").value.trim();
  const answer = $("answer").value.trim();
  if (!title || !answer) {
    showToast("题目和答案不能为空", "error");
    return;
  }

  const subjectVal = $("questionSubject").value;
  const subject_id = subjectVal ? Number(subjectVal) : null;

  const url = id ? `/api/admin/questions/${id}` : "/api/admin/questions";
  const res = await apiFetch(url, {
    method: id ? "PUT" : "POST",
    body: JSON.stringify({
      title,
      question_type: $("questionType").value,
      options: $("options").value.trim(),
      answer,
      analysis: $("analysis").value.trim(),
      verified: $("verified").checked,
      subject_id,
    }),
  });
  const saved = await res.json();
  state.selectedId = saved.id;
  await refreshAll();
  showToast(id ? "题目已更新" : "题目已新增", "success");
}

async function deleteCurrent() {
  const id = $("qid").value;
  if (!id || !confirm("确定删除这条题目？")) return;
  await apiFetch(`/api/admin/questions/${id}`, { method: "DELETE" });
  state.selectedIds.delete(Number(id));
  state.selectedId = null;
  $("detail").reset();
  $("qid").value = "";
  await refreshAll();
  showToast("题目已删除", "success");
}

function newQuestion() {
  state.selectedId = null;
  $("detail").reset();
  $("qid").value = "";
  $("questionType").value = "single";
  const currentSubjectFilter = $("subjectFilter").value;
  $("questionSubject").value = currentSubjectFilter && currentSubjectFilter !== "0" ? currentSubjectFilter : "";
  $("verified").checked = true;
  $("meta").textContent = "新增题目（保存后自动写入题库）";
  renderList();
  $("title").focus();
}

async function runBatchAction(action) {
  const ids = Array.from(state.selectedIds);
  if (!ids.length) return;

  if (action === "delete" && !confirm(`确定删除已选的 ${ids.length} 道题目？此操作不可恢复。`)) {
    return;
  }

  const body = { question_ids: ids, action };
  if (action === "move_subject") {
    body.subject_id = Number($("batchTargetSubject").value || 0);
  }

  const res = await apiFetch("/api/admin/questions/batch", {
    method: "POST",
    body: JSON.stringify(body),
  });
  const data = await res.json();
  state.selectedIds.clear();
  if (action === "delete") {
    state.selectedId = null;
    $("detail").reset();
    $("qid").value = "";
  }
  await refreshAll();
  showToast(`批量操作完成，共影响 ${data.affected} 道题目`, "success");
}

// ==== 导入导出 ====

async function exportJson() {
  const res = await apiFetch("/api/admin/export");
  const data = await res.json();
  download("ocs-ai-bank-export.json", JSON.stringify(data, null, 2), "application/json");
  showToast(`已导出 ${data.items?.length || 0} 条 JSON 题目`, "success");
}

async function exportCsv() {
  const res = await apiFetch("/api/admin/export.csv");
  download("ocs-ai-bank-export.csv", await res.text(), "text/csv;charset=utf-8");
  showToast("CSV 导出完成", "success");
}

async function importJson(file) {
  if (!file) return;
  try {
    const text = await file.text();
    const data = JSON.parse(text);
    const payload = Array.isArray(data) ? { items: data } : data;
    const res = await apiFetch("/api/admin/import", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const result = await res.json();
    await refreshAll();
    showToast(`已导入 ${result.imported} 条题目`, "success");
  } finally {
    $("importFile").value = "";
  }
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

// ==== AI 配置 ====

async function loadAiConfig() {
  const res = await apiFetch("/api/admin/ai-config");
  const config = await res.json();
  const providers = config.providers || {};
  state.providers = providers.providers || [];
  state.activeProvider = providers.active || "";
  state.ollamaPreset = providers.ollama_preset || null;
  state.enableFailover = Boolean(config.enable_failover);
  $("aiEnableFailover").checked = state.enableFailover;

  const failoverText = state.enableFailover ? " · 故障切换已开启" : "";
  $("aiConfigMeta").textContent = config.has_api_key
    ? `当前：${config.model} · ${config.wire_api} · Key ${config.api_key_masked}${failoverText}`
    : `当前：${config.model} · ${config.wire_api} · 未配置 Key${failoverText}`;

  renderProviders();
  const active = state.providers.find((provider) => provider.name === state.activeProvider);
  fillAiForm(
    active || {
      name: state.activeProvider || "默认服务商",
      wire_api: config.wire_api,
      base_url: config.base_url,
      model: config.model,
      reasoning_effort: config.reasoning_effort,
      store: config.store,
      timeout_seconds: config.timeout_seconds,
    },
  );
}

async function saveAiConfig() {
  const payload = readAiForm();
  const res = await apiFetch("/api/admin/ai-config", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
  const config = await res.json();
  $("aiApiKey").value = "";
  $("aiConfigMeta").textContent = config.has_api_key
    ? `已生效 · 当前 Key：${config.api_key_masked}`
    : "已生效 · 当前未配置 API Key";
  await loadAiConfig();
  showToast("AI 配置已保存并生效", "success");
}

async function saveProvider(event) {
  event.preventDefault();
  await apiFetch("/api/admin/ai-providers", {
    method: "POST",
    body: JSON.stringify(readAiForm()),
  });
  $("aiApiKey").value = "";
  await loadAiConfig();
  showToast("服务商已保存", "success");
}

async function deleteCurrentProvider() {
  const name = $("aiProviderName").value.trim();
  if (!name || !confirm(`确定删除服务商 ${name}？`)) return;
  await apiFetch(`/api/admin/ai-providers/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
  await loadAiConfig();
  showToast(`已删除服务商 ${name}`, "success");
}

async function activateCurrentProvider() {
  const name = $("aiProviderName").value.trim();
  if (!name) {
    showToast("请先选择或填写服务商名称", "error");
    return;
  }
  const res = await apiFetch(`/api/admin/ai-providers/${encodeURIComponent(name)}/activate`, {
    method: "POST",
  });
  const result = await res.json();
  $("aiConfigMeta").textContent = `已启用：${result.provider.name}`;
  await loadAiConfig();
  showToast(`已切换至服务商 ${result.provider.name}`, "success");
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
    enable_failover: $("aiEnableFailover").checked,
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
            <strong>${escapeHtml(provider.name)}${provider.name === state.activeProvider ? " · 当前启用" : ""}</strong>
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
  loadAiConfig().catch(handleError);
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
  fillAiForm(
    state.ollamaPreset || {
      name: "Ollama 本地 qwen3.5:9b",
      wire_api: "ollama_chat",
      base_url: "http://localhost:11434/api/chat",
      api_key: "ollama",
      model: "qwen3.5:9b",
      reasoning_effort: "medium",
      store: false,
      timeout_seconds: 180,
    },
  );
  $("aiApiKey").value = "ollama";
}

async function testAiConfig() {
  $("aiConfigMeta").textContent = "正在测试连接...";
  const res = await apiFetch("/api/admin/ai-config/test", { method: "POST" });
  const result = await res.json();
  $("aiConfigMeta").textContent = result.ok
    ? `测试成功：${result.provider} / ${result.model} / 答案 ${result.answer} / ${result.elapsed_seconds}s`
    : `测试失败：${result.error} / ${result.elapsed_seconds || 0}s`;
  showToast(result.ok ? "AI 连接测试通过" : `测试失败：${result.error}`, result.ok ? "success" : "error");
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
  const res = await apiFetch("/api/admin/ai-config/models", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  const result = await res.json();
  if (!result.ok) {
    $("aiConfigMeta").textContent = `获取失败：${result.error}`;
    showToast(`获取模型列表失败：${result.error}`, "error");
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

// ==== 调用日志 ====

async function loadLogs() {
  const params = new URLSearchParams({
    limit: String(state.logs.limit),
    offset: String(state.logs.offset),
  });
  const res = await apiFetch(`/api/admin/logs?${params}`);
  const data = await res.json();
  state.logs.total = data.total || 0;
  state.logs.limit = data.limit || state.logs.limit;
  state.logs.offset = data.offset || 0;
  $("logs").innerHTML = data.items.length
    ? data.items
        .map(
          (log) => `
          <div class="log-entry">
            <div class="log-row">
              <strong class="${log.success ? "" : "log-fail"}">${log.success ? "成功" : "失败"}</strong>
              <span>${escapeHtml(log.provider || "-")}${log.model ? ` / ${escapeHtml(log.model)}` : ""}</span>
              <span class="log-title" title="${escapeHtml(log.question_title || "")}">${escapeHtml(log.question_title || "")}</span>
              <span>${log.duration_ms || 0} ms</span>
              <span>${escapeHtml(log.created_at || "")}</span>
            </div>
            ${!log.success && log.error ? `<div class="log-error">${escapeHtml(log.error)}</div>` : ""}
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

// ==== 科目管理 ====

function switchTab(tab) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });
  $("questionsTab").hidden = tab !== "questions";
  $("subjectsTab").hidden = tab !== "subjects";
  if (tab === "subjects") {
    loadSubjects(true).catch(handleError);
  }
}

async function loadSubjects(withDetails = false) {
  const res = await apiFetch("/api/admin/subjects");
  const data = await res.json();
  subjectState.subjects = data.subjects || [];
  populateSubjectSelects();
  renderSubjects();
  if (withDetails) {
    await Promise.all([loadSubjectStats(), loadUnmapped()]);
  }
}

function renderSubjects() {
  const grid = $("subjectGrid");
  const search = $("subjectSearch").value.trim().toLowerCase();

  const filtered = subjectState.subjects.filter((s) => {
    if (!search) return true;
    const inName = String(s.name || "").toLowerCase().includes(search);
    const inAliases = Array.isArray(s.aliases) && s.aliases.some((a) => String(a).toLowerCase().includes(search));
    return inName || inAliases;
  });

  if (filtered.length === 0) {
    grid.innerHTML = '<p class="meta">暂无匹配的科目</p>';
    return;
  }

  grid.innerHTML = filtered
    .map(
      (s) => `
    <article class="subject-card" style="border-left-color: ${escapeHtml(s.color || "#3B82F6")}" data-id="${s.id}">
      <div>
        <div class="subject-header">
          <div class="subject-icon">${escapeHtml(s.icon || "📚")}</div>
          <div class="subject-info">
            <h3 class="subject-name">${escapeHtml(s.name)}</h3>
            <div class="subject-count">${s.actual_count || 0} 道题目</div>
          </div>
        </div>
        <div class="subject-meta">
          ${
            Array.isArray(s.aliases) && s.aliases.length > 0
              ? s.aliases
                  .slice(0, 3)
                  .map((a) => `<span class="subject-badge">${escapeHtml(a)}</span>`)
                  .join("")
              : ""
          }
          ${s.aliases && s.aliases.length > 3 ? `<span class="subject-badge">+${s.aliases.length - 3}</span>` : ""}
        </div>
      </div>
      <div class="subject-card-actions">
        <button type="button" class="sm-btn view-subject-questions" data-id="${s.id}">查看题目</button>
        <button type="button" class="ghost-btn sm-btn edit-subject-btn" data-id="${s.id}">编辑</button>
      </div>
    </article>
  `,
    )
    .join("");

  grid.querySelectorAll(".view-subject-questions").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.id;
      $("subjectFilter").value = id;
      state.questions.offset = 0;
      state.selectedId = null;
      switchTab("questions");
      loadQuestions().catch(handleError);
    });
  });

  grid.querySelectorAll(".edit-subject-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      editSubject(Number(btn.dataset.id)).catch(handleError);
    });
  });
}

async function loadSubjectStats() {
  const res = await apiFetch("/api/admin/stats/subjects");
  const data = await res.json();

  const distribution = data.distribution || [];
  const totalQuestions = distribution.reduce((sum, item) => sum + item.count, 0);
  const uncategorizedItem = distribution.find((item) => item.subject_id == null);
  const uncategorizedCount = uncategorizedItem ? uncategorizedItem.count : 0;
  const classifiedCount = totalQuestions - uncategorizedCount;
  const topClassified = distribution.find((item) => item.subject_id != null);

  $("subjectStats").innerHTML = [
    ["科目总数", subjectState.subjects.length],
    ["已分类题目", classifiedCount],
    ["未分类题目", uncategorizedCount],
    ["题量最多科目", topClassified ? `${topClassified.subject} (${topClassified.count})` : "-"],
  ]
    .map(([label, value]) => `<div class="stat"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></div>`)
    .join("");
}

async function loadUnmapped() {
  const res = await apiFetch("/api/admin/subjects/unmapped");
  const data = await res.json();
  subjectState.unmapped = data.unmapped || [];
  renderUnmapped();
}

function renderUnmapped() {
  const list = $("unmappedList");
  if (subjectState.unmapped.length === 0) {
    list.innerHTML = '<p class="meta">当前没有未映射的 AI 识别科目</p>';
    return;
  }

  list.innerHTML = subjectState.unmapped
    .map(
      (item, idx) => `
    <div class="unmapped-item">
      <div class="unmapped-info">
        <strong>${escapeHtml(item.ai_detected_subject)}</strong>
        <p class="meta">${item.count} 道题目 · 平均置信度 ${(Number(item.avg_confidence || 0) * 100).toFixed(0)}%</p>
      </div>
      <div class="unmapped-actions">
        <button type="button" class="sm-btn create-from-unmapped" data-idx="${idx}">创建科目</button>
      </div>
    </div>
  `,
    )
    .join("");

  list.querySelectorAll(".create-from-unmapped").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = subjectState.unmapped[Number(btn.dataset.idx)];
      if (item) createSubjectFrom(item.ai_detected_subject);
    });
  });
}

function newSubject() {
  subjectState.selectedSubjectId = null;
  $("subjectModalTitle").textContent = "新增科目";
  $("subjectId").value = "";
  $("subjectName").value = "";
  $("subjectIcon").value = "📚";
  $("subjectColor").value = "#3B82F6";
  $("subjectAliases").value = "";
  $("subjectKeywords").value = "";
  $("subjectDescription").value = "";
  $("deleteSubject").style.display = "none";
  $("subjectModal").hidden = false;
  $("subjectName").focus();
}

async function editSubject(id) {
  subjectState.selectedSubjectId = id;
  $("subjectModalTitle").textContent = "编辑科目";

  const res = await apiFetch(`/api/admin/subjects/${id}`);
  const data = await res.json();
  const subject = data.subject;

  $("subjectId").value = subject.id;
  $("subjectName").value = subject.name || "";
  $("subjectIcon").value = subject.icon || "📚";
  $("subjectColor").value = subject.color || "#3B82F6";
  $("subjectAliases").value = Array.isArray(subject.aliases) ? subject.aliases.join("\n") : "";
  $("subjectKeywords").value = Array.isArray(subject.keywords) ? subject.keywords.join("\n") : "";
  $("subjectDescription").value = subject.description || "";
  $("deleteSubject").style.display = "inline-flex";
  $("subjectModal").hidden = false;
}

function createSubjectFrom(name) {
  newSubject();
  $("subjectName").value = name;
  $("subjectAliases").value = name;
}

async function saveSubject(event) {
  event.preventDefault();

  const id = $("subjectId").value;
  const name = $("subjectName").value.trim();
  const icon = $("subjectIcon").value.trim() || "📚";
  const color = $("subjectColor").value || "#3B82F6";
  const aliases = $("subjectAliases")
    .value.split("\n")
    .map((a) => a.trim())
    .filter(Boolean);
  const keywords = $("subjectKeywords")
    .value.split("\n")
    .map((k) => k.trim())
    .filter(Boolean);
  const description = $("subjectDescription").value.trim();

  if (!name) {
    showToast("请输入科目名称", "error");
    return;
  }

  const body = { name, icon, color, aliases, keywords, description };
  await apiFetch(id ? `/api/admin/subjects/${id}` : "/api/admin/subjects", {
    method: id ? "PUT" : "POST",
    body: JSON.stringify(body),
  });

  closeSubjectModal();
  await loadSubjects(true);
  showToast(id ? "科目已更新" : "科目已创建", "success");
}

async function deleteSubject() {
  const id = $("subjectId").value;
  if (!id) return;
  if (!confirm("确定删除此科目？该科目的题目将归入未分类。")) return;

  await apiFetch(`/api/admin/subjects/${id}`, { method: "DELETE" });
  closeSubjectModal();
  await loadSubjects(true);
  await loadQuestions();
  await loadStats();
  showToast("科目已删除", "success");
}

async function remapSubjects() {
  if (!confirm("确定对所有未分类题目执行智能归类（AI 识别名映射 + 关键词兜底匹配）？")) return;

  $("remapSubjects").disabled = true;
  $("remapSubjects").textContent = "归类中...";
  try {
    const res = await apiFetch("/api/admin/subjects/remap?include_keywords=true", { method: "POST" });
    const data = await res.json();
    await loadSubjects(true);
    await loadStats();
    await loadQuestions();
    showToast(data.msg || "重映射完成", "success");
  } finally {
    $("remapSubjects").disabled = false;
    $("remapSubjects").textContent = "批量智能归类";
  }
}

function closeSubjectModal() {
  $("subjectModal").hidden = true;
}

// ==== 统一刷新与事件绑定 ====

async function refreshAll() {
  await loadSubjects(false);
  await Promise.all([loadStats(), loadQuestions(), loadLogs()]);
}

async function initApp() {
  try {
    const statusRes = await fetch("/api/admin/auth/status");
    if (statusRes.ok) {
      const status = await statusRes.json();
      if (status.auth_required && !state.adminToken) {
        openTokenModal();
        return;
      }
    }
    await refreshAll();
  } catch (err) {
    handleError(err);
  }
}

// 标签切换
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

// 令牌弹窗
$("openTokenModal").addEventListener("click", openTokenModal);
$("closeTokenModal").addEventListener("click", closeTokenModal);
$("closeTokenBackdrop").addEventListener("click", closeTokenModal);
$("tokenForm").addEventListener("submit", (e) => saveAdminToken(e).catch(handleError));
$("clearTokenBtn").addEventListener("click", () => clearAdminToken().catch(handleError));

// 题库筛选与分页
$("reload").addEventListener("click", () => refreshAll().catch(handleError));
$("search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    state.questions.offset = 0;
    loadQuestions().catch(handleError);
  }
});
$("subjectFilter").addEventListener("change", () => {
  state.questions.offset = 0;
  state.selectedId = null;
  loadQuestions().catch(handleError);
});
$("type").addEventListener("change", () => {
  state.questions.offset = 0;
  state.selectedId = null;
  loadQuestions().catch(handleError);
});
$("verifiedFilter").addEventListener("change", () => {
  state.questions.offset = 0;
  state.selectedId = null;
  loadQuestions().catch(handleError);
});
$("questionPageSize").addEventListener("change", () => {
  state.questions.limit = Number($("questionPageSize").value);
  state.questions.offset = 0;
  localStorage.setItem("ocsQuestionPageSize", String(state.questions.limit));
  loadQuestions().catch(handleError);
});
$("prevQuestions").addEventListener("click", () => {
  state.questions.offset = Math.max(0, state.questions.offset - state.questions.limit);
  loadQuestions().catch(handleError);
});
$("nextQuestions").addEventListener("click", () => {
  if (state.questions.offset + state.questions.limit < state.questions.total) {
    state.questions.offset += state.questions.limit;
    loadQuestions().catch(handleError);
  }
});

// 批量选择与操作
$("selectAllQuestions").addEventListener("change", (event) => {
  if (event.target.checked) {
    state.items.forEach((item) => state.selectedIds.add(item.id));
  } else {
    state.items.forEach((item) => state.selectedIds.delete(item.id));
  }
  renderList();
});
$("batchMoveSubject").addEventListener("click", () => runBatchAction("move_subject").catch(handleError));
$("batchVerify").addEventListener("click", () => runBatchAction("verify").catch(handleError));
$("batchDelete").addEventListener("click", () => runBatchAction("delete").catch(handleError));
$("clearSelection").addEventListener("click", () => {
  state.selectedIds.clear();
  renderList();
});

// 题目 CRUD & 导入导出
$("newBtn").addEventListener("click", newQuestion);
$("detail").addEventListener("submit", (event) => saveCurrent(event).catch(handleError));
$("deleteBtn").addEventListener("click", () => deleteCurrent().catch(handleError));
$("exportJson").addEventListener("click", () => exportJson().catch(handleError));
$("exportCsv").addEventListener("click", () => exportCsv().catch(handleError));
$("importFile").addEventListener("change", (event) => importJson(event.target.files[0]).catch(handleError));

// AI 配置
$("openAiConfig").addEventListener("click", openAiConfig);
$("closeAiConfig").addEventListener("click", closeAiConfig);
$("closeAiConfigBackdrop").addEventListener("click", closeAiConfig);
$("newProvider").addEventListener("click", newProvider);
$("applyOllamaPreset").addEventListener("click", applyOllamaPreset);
$("saveAiConfig").addEventListener("click", () => saveAiConfig().catch(handleError));
$("fetchModels").addEventListener("click", () => fetchModels().catch(handleError));
$("aiModelSelect").addEventListener("change", chooseFetchedModel);
$("providerForm").addEventListener("submit", (event) => saveProvider(event).catch(handleError));
$("activateProvider").addEventListener("click", () => activateCurrentProvider().catch(handleError));
$("deleteProvider").addEventListener("click", () => deleteCurrentProvider().catch(handleError));
$("testAiConfig").addEventListener("click", () => testAiConfig().catch(handleError));

// 日志分页
$("reloadLogs").addEventListener("click", () => loadLogs().catch(handleError));
$("logPageSize").addEventListener("change", () => changeLogPageSize().catch(handleError));
$("prevLogs").addEventListener("click", () => prevLogPage().catch(handleError));
$("nextLogs").addEventListener("click", () => nextLogPage().catch(handleError));

// 科目管理
$("newSubject").addEventListener("click", newSubject);
$("refreshSubjects").addEventListener("click", () => loadSubjects(true).catch(handleError));
$("remapSubjects").addEventListener("click", () => remapSubjects().catch(handleError));
$("subjectSearch").addEventListener("input", renderSubjects);
$("subjectForm").addEventListener("submit", (event) => saveSubject(event).catch(handleError));
$("deleteSubject").addEventListener("click", () => deleteSubject().catch(handleError));
$("closeSubjectModal").addEventListener("click", closeSubjectModal);
$("closeSubjectBackdrop").addEventListener("click", closeSubjectModal);

// Esc 关闭弹窗
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!$("tokenModal").hidden) closeTokenModal();
  if (!$("subjectModal").hidden) closeSubjectModal();
  if (!$("aiConfigModal").hidden) closeAiConfig();
});

initApp();
