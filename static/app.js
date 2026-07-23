const state = {
  authors: [],
  selected: null,
};

const el = (id) => document.getElementById(id);

function setStatus(text, kind = "") {
  const node = el("status");
  node.textContent = text || "";
  node.className = `status ${kind}`;
}

function fmt(value) {
  if (value === null || value === undefined || value === "") return "-";
  if (typeof value === "number") return value.toLocaleString("zh-CN");
  return value;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function loadAuthors() {
  const data = await api("/api/authors");
  state.authors = data.authors || [];
  renderAuthors();
}

function renderAuthors() {
  el("authorCount").textContent = state.authors.length;
  const container = el("authors");
  if (!state.authors.length) {
    container.innerHTML = `<div class="empty">还没有本地博主数据。</div>`;
    return;
  }
  container.innerHTML = "";
  for (const author of state.authors) {
    const item = document.createElement("div");
    item.className = `author-item ${state.selected === author.sec_user_id ? "active" : ""}`;
    item.innerHTML = `
      <div class="author-title">${author.nickname || "未命名博主"}</div>
      <div class="meta">${author.post_count || 0} 条 metadata · ${author.sec_user_id || ""}</div>
    `;
    item.addEventListener("click", () => selectAuthor(author.sec_user_id));
    container.appendChild(item);
  }
}

async function selectAuthor(secUserId) {
  state.selected = secUserId;
  renderAuthors();
  const data = await api(`/api/authors/${encodeURIComponent(secUserId)}`);
  const author = data.author || {};
  el("selectedTitle").textContent = author.nickname || "视频列表";
  el("selectedMeta").textContent = `${author.post_count || (data.posts || []).length} 条本地 metadata`;
  renderVideos(author, data.posts || []);
}

function renderVideos(author, posts) {
  const container = el("videos");
  if (!posts.length) {
    container.className = "video-list empty";
    container.textContent = "暂无视频 metadata";
    return;
  }
  container.className = "video-list";
  container.innerHTML = "";
  for (const post of posts) {
    const stats = post.statistics || {};
    const item = document.createElement("div");
    item.className = "video-item";
    item.innerHTML = `
      <div class="video-title">${post.desc || post.aweme_id}</div>
      <div class="meta">${post.aweme_id} · ${post.url ? `<a href="${post.url}" target="_blank">打开抖音</a>` : ""}</div>
      <div class="metrics">
        <span>赞 ${fmt(stats.digg_count)}</span>
        <span>评 ${fmt(stats.comment_count)}</span>
        <span>藏 ${fmt(stats.collect_count)}</span>
        <span>转 ${fmt(stats.share_count)}</span>
      </div>
      <div class="video-actions">
        <span class="downloaded">${post.downloaded ? "已下载" : ""}</span>
        <button class="small" ${post.downloaded ? "disabled" : ""}>${post.downloaded ? "已下载" : "下载视频"}</button>
      </div>
    `;
    const button = item.querySelector("button");
    if (!post.downloaded) {
      button.addEventListener("click", () => downloadVideo(author.sec_user_id, post.aweme_id, button));
    }
    container.appendChild(item);
  }
}

async function downloadVideo(secUserId, awemeId, button) {
  button.disabled = true;
  button.textContent = "下载中";
  try {
    const data = await api("/api/download", {
      method: "POST",
      body: JSON.stringify({ sec_user_id: secUserId, aweme_id: awemeId }),
    });
    setStatus(`已下载 ${awemeId}，${fmt(data.bytes_written)} bytes`, "ok");
    await selectAuthor(secUserId);
  } catch (err) {
    button.disabled = false;
    button.textContent = "下载视频";
    setStatus(err.message, "error");
  }
}

el("collectForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = el("authorInput").value.trim();
  const limit = Number(el("limitInput").value || 30);
  if (!input) {
    setStatus("请先粘贴博主名片分享链接或用户页 URL。", "error");
    return;
  }
  const submit = event.submitter;
  submit.disabled = true;
  setStatus("正在拉取 metadata...");
  try {
    const data = await api("/api/collect", {
      method: "POST",
      body: JSON.stringify({ input, limit }),
    });
    setStatus(`已保存 ${data.posts.length} 条 metadata`, "ok");
    await loadAuthors();
    await selectAuthor(data.author.sec_user_id);
  } catch (err) {
    setStatus(err.message, "error");
  } finally {
    submit.disabled = false;
  }
});

el("refreshBtn").addEventListener("click", () => loadAuthors().catch((err) => setStatus(err.message, "error")));

loadAuthors().catch((err) => setStatus(err.message, "error"));
