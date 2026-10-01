const state = {
  stats: null,
  currentQuery: "AI agents",
  searchMode: "hybrid",
  contextSource: "",
  contextMedium: "",
  selectedItem: null,
  protocolRunId: null,
  timelineEventType: "",
  timelineLayer: "",
  timelineVector: "",
  timelineScale: "month",
  timelineSource: "",
  timelineQuery: "",
  nodeCapabilityQuery: "",
  nodeCapabilityMode: "",
  nodeCapabilityData: null,
  nodeCapabilitySelection: null,
  turnPlatform: "",
  turnType: "",
  turnQuery: "",
  lineageQuery: "",
  mediaQueueStatus: "",
  mediaQueueType: "",
  mediaQueueTarget: "",
  mediaQueueQuery: "",
  selectedLoraDataset: "",
  actorDirectoryQuery: "",
  actorDirectoryGroup: "",
  actorDirectoryRole: "",
  actorDirectorySource: "",
  selectedActor: null,
  creatorQuery: "",
  creatorType: "",
  creatorSource: "",
  creatorContactType: "",
  selectedCreator: null,
  selectedTurn: null,
  selectedTopicGroup: "",
  selectedGroupingRefresh: "",
  lineage: null,
  pages: {
    items: 1,
    creators: 1,
    nodeCapabilityTimeline: 1,
    nodeCapabilityNodes: 1,
    nodeCapabilityCaps: 1,
    nodeCapabilitySkills: 1,
    nodeCapabilityAssets: 1,
    timeline: 1,
    timelineMetrics: 1,
    turns: 1,
    turnSources: 1,
    wisdomCards: 1,
    lineageTurns: 1,
    lineageLearning: 1,
    lineageResults: 1,
    mediaJobs: 1,
    actorDirectory: 1,
    dependencies: 1,
    dependencyCreators: 1,
    articles: 1,
    protocols: 1,
  },
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const PAGE_SIZE = {
  items: 16,
  creators: 12,
  nodeCapabilityTimeline: 18,
  nodeCapabilityNodes: 10,
  nodeCapabilityCaps: 10,
  nodeCapabilitySkills: 12,
  nodeCapabilityAssets: 12,
  timeline: 16,
  timelineMetrics: 14,
  turns: 8,
  turnSources: 8,
  wisdomCards: 8,
  lineageTurns: 10,
  lineageLearning: 12,
  lineageResults: 12,
  mediaJobs: 12,
  actorDirectory: 12,
  dependencies: 12,
  dependencyCreators: 12,
  articles: 20,
  protocols: 16,
};

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

function compactNumber(value) {
  return new Intl.NumberFormat("en", { notation: "compact" }).format(value || 0);
}

function compactHours(value) {
  const hours = Number(value || 0);
  if (!hours) return "0h";
  if (hours < 1) return `${Math.round(hours * 60)}m`;
  return `${new Intl.NumberFormat("en", { maximumFractionDigits: hours < 10 ? 1 : 0 }).format(hours)}h`;
}

function formatUsd(value) {
  const dollars = Number(value || 0);
  const fractionDigits = dollars > 0 && dollars < 1 ? 4 : 2;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(dollars);
}

function formatDurationMs(value) {
  const ms = Number(value || 0);
  if (!ms) return "0m";
  const seconds = ms / 1000;
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = seconds / 60;
  if (minutes < 60) return `${Math.round(minutes)}m`;
  const hours = minutes / 60;
  if (hours < 24) return `${hours.toFixed(hours < 10 ? 1 : 0)}h`;
  return `${(hours / 24).toFixed(1)}d`;
}

function formatDurationSeconds(value) {
  return formatDurationMs(Number(value || 0) * 1000);
}

function formatDateTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("en", { month: "short", day: "2-digit", hour: "numeric", minute: "2-digit" }).format(date);
}

function formatBytes(value) {
  const bytes = Number(value || 0);
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function shortText(value, chars = 240) {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  return text.length > chars ? `${text.slice(0, chars - 3)}...` : text;
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("en", { year: "numeric", month: "short", day: "2-digit" }).format(date);
}

function lineList(value) {
  return String(value || "")
    .split(/\n|;/)
    .map((part) => part.trim())
    .filter(Boolean);
}

function markdownToHtml(md) {
  return escapeHtml(md)
    .replace(/^# (.*)$/gm, "<h2>$1</h2>")
    .replace(/^## (.*)$/gm, "<h3>$1</h3>")
    .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
    .replace(/^- (.*)$/gm, "<p class=\"bullet\">$1</p>")
    .replace(/```([\s\S]*?)```/g, "<pre>$1</pre>")
    .replace(/\n{2,}/g, "<br><br>");
}

function row(title, desc, chips = [], onClick, cardType = "") {
  const el = document.createElement("div");
  el.className = "row hapa-entering"; /* motion vocabulary (dg27-adopt-secondbrain-motion) */
  el.tabIndex = 0;
  /* Hapa Card chip granularity: type hue + state light (design audit 2026-06-09, dg26-secondbrain-cards) */
  if (cardType) el.dataset.cardType = String(cardType).toLowerCase();
  el.innerHTML = `
    <div class="row-title">${escapeHtml(title)}</div>
    <div class="row-desc">${desc || ""}</div>
    <div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
    <span class="row-state-light" aria-hidden="true"></span>
  `;
  if (onClick) {
    el.addEventListener("click", onClick);
    el.addEventListener("keydown", (event) => {
      if (event.key === "Enter") onClick();
    });
  }
  return el;
}

function parseJsonObject(value) {
  if (!value) return {};
  if (typeof value === "object") return value;
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function itemMedia(item) {
  const metadata = parseJsonObject(item.metadata_json);
  const mediaAssets = item.media_assets || metadata.media_assets || [];
  const embedAsset = mediaAssets.find((asset) => asset.embed_url) || {};
  const thumbAsset = mediaAssets.find((asset) => asset.asset_type === "thumbnail") || {};
  const videoId = metadata.youtube_video_id || (item.source_system === "youtube" ? item.external_id : "");
  const encodedId = videoId ? encodeURIComponent(videoId) : "";
  const thumbnailUrl = item.image_url || thumbAsset.thumbnail_url || metadata.youtube_thumbnail_url || (encodedId ? `https://i.ytimg.com/vi/${encodedId}/hqdefault.jpg` : "");
  const embedUrl = embedAsset.embed_url || metadata.youtube_embed_url || (encodedId ? `https://www.youtube-nocookie.com/embed/${encodedId}` : "");
  const watchUrl = item.canonical_url || metadata.youtube_watch_url || (encodedId ? `https://www.youtube.com/watch?v=${encodedId}` : "");
  return { videoId, thumbnailUrl, embedUrl, watchUrl, mediaAssets };
}

function itemRow(item, desc, chips = [], onClick) {
  const el = row(item.title, desc, chips, onClick, item.medium || item.kind || "");
  const media = itemMedia(item);
  if (media.thumbnailUrl) {
    el.classList.add("media-row");
    el.insertAdjacentHTML(
      "afterbegin",
      `<img class="media-row-thumb" src="${escapeHtml(media.thumbnailUrl)}" alt="" loading="lazy" />`
    );
  }
  return el;
}

function itemVideoEmbed(item) {
  const media = itemMedia(item);
  if (!media.embedUrl && !media.thumbnailUrl) return "";
  const title = escapeHtml(item.title || "YouTube video");
  return `
    <section class="item-media-panel">
      ${media.embedUrl ? `
        <iframe
          class="item-video-embed"
          src="${escapeHtml(media.embedUrl)}"
          title="${title}"
          loading="lazy"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          allowfullscreen></iframe>
      ` : `<img class="item-video-poster" src="${escapeHtml(media.thumbnailUrl)}" alt="" loading="lazy" />`}
      <div class="item-media-actions">
        ${media.watchUrl ? `<a href="${escapeHtml(media.watchUrl)}" target="_blank" rel="noreferrer">Open on YouTube</a>` : ""}
        ${media.thumbnailUrl ? `<a href="${escapeHtml(media.thumbnailUrl)}" target="_blank" rel="noreferrer">Open thumbnail</a>` : ""}
      </div>
    </section>
  `;
}

function renderStats(stats) {
  state.stats = stats;
  const masterSkills = stats.master_skills ?? stats.skills;
  const nodeCapabilities = stats.node_capabilities ?? stats.hapa_node_skills;
  $("#statsStrip").innerHTML = `<span class="status-dot"></span><span>${compactNumber(stats.items)} items / ${compactNumber(stats.chunks)} chunks / ${compactNumber(stats.hapa_nodes)} nodes / ${compactNumber(nodeCapabilities)} capabilities / ${compactNumber(masterSkills)} master skills / ${compactNumber(stats.creator_profiles)} creators</span>`;
  const statGrid = $("#statGrid");
  const cells = [
    ["Items", stats.items],
    ["Exposures", stats.exposures],
    ["Chunks", stats.chunks],
    ["Bodies", stats.knowledge_bodies],
    ["Master Skills", masterSkills],
    ["Node Caps", nodeCapabilities],
    ["Using Caps", stats.node_capabilities_using],
    ["Enhance Caps", stats.node_capabilities_enhancing],
    ["Actors", stats.actors],
    ["Attr", stats.information_attributions],
    ["Memory", stats.actor_memory_states],
    ["Agents", stats.agent_profiles],
    ["Harnesses", stats.harness_profiles],
    ["Bridges", stats.capability_bridges],
    ["Node I/O", stats.node_space_activity],
    ["Timeline", stats.timeline_events],
    ["Creators", stats.creator_profiles],
    ["Youtubers", stats.youtubers],
    ["Deps", stats.dependency_items],
    ["Dep Creators", stats.dependency_creators],
    ["Contacts", stats.creator_contacts],
    ["Creator Media", stats.creator_media_assets],
    ["Creator Jobs", stats.creator_enrichment_jobs],
    ["AI Turns", stats.ai_chat_turns],
    ["Turn Cards", stats.hapa_turn_cards],
    ["Lineage", stats.turn_result_links],
    ["Wisdom", stats.turn_wisdom_cards],
    ["Visual Assets", stats.hapa_visual_assets],
    ["Media Queue", stats.media_generation_jobs],
    ["Queued Img", stats.media_generation_queued_images],
    ["Done Img", stats.media_generation_generated_images],
    ["Open Loops", stats.open_sharpening_runs],
    ["Terms", stats.semantic_terms],
    ["Taste", stats.taste_terms],
    ["Claims", stats.claims],
    ["Jobs", stats.enrichment_jobs],
    ["Topics", stats.topics],
    ["Hapa Nodes", stats.hapa_nodes],
    ["Node Visuals", stats.node_capability_visual_assets],
    ["Node Visual Done", stats.node_capability_visual_assets_generated],
    ["Node Visual Queue", stats.node_capability_visual_assets_queued],
    ["Articles", stats.articles],
    ["Entities", stats.entities],
  ];
  statGrid.innerHTML = cells.map(([label, value]) => `
    <div class="stat"><strong>${compactNumber(value)}</strong><span class="meta">${label}</span></div>
  `).join("") + (stats.by_system || []).slice(0, 6).map((row) => `
    <div class="stat"><strong>${compactNumber(row.items)}</strong><span class="meta">${escapeHtml(row.source_system)}</span></div>
  `).join("");
}

const PIE_COLORS = ["#22d3ee", "#d946ef", "#f59e0b", "#34d399", "#fb7185", "#a78bfa", "#facc15", "#38bdf8", "#14b8a6", "#e5edf8"];

function renderPieChart(pie, pieSelector, legendSelector) {
  const total = (pie || []).reduce((sum, slice) => sum + Number(slice.lines || 0), 0);
  let cursor = 0;
  const stops = (pie || []).map((slice, index) => {
    const start = cursor;
    const pct = total ? (Number(slice.lines || 0) / total) * 100 : 0;
    cursor += pct;
    const color = PIE_COLORS[index % PIE_COLORS.length];
    slice.color = color;
    return `${color} ${start.toFixed(2)}% ${cursor.toFixed(2)}%`;
  });
  const pieEl = $(pieSelector);
  if (pieEl) {
    pieEl.style.background = stops.length ? `conic-gradient(${stops.join(", ")})` : "rgba(15, 23, 42, 0.7)";
    pieEl.innerHTML = `<span>${compactNumber(total)}<small>lines</small></span>`;
  }
  const legend = $(legendSelector);
  if (legend) {
    legend.innerHTML = (pie || []).map((slice) => `
      <div class="creation-legend-row">
        <i style="--slice:${escapeHtml(slice.color)}"></i>
        <span>${escapeHtml(slice.label)}</span>
        <strong>${compactNumber(slice.lines)}</strong>
        <em>${Number(slice.pct || 0).toFixed(1)}%</em>
      </div>
    `).join("");
  }
}

async function loadCreationMetrics() {
  const data = await api("/api/creation-metrics");
  renderCreationMetrics(data);
}

function renderCreationMetrics(data) {
  const counts = data.counts || {};
  $("#creationMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.content_lines)} content lines</span>
    <span class="chip">${compactNumber(counts.code_lines)} LOC</span>
    <span class="chip">${compactNumber(counts.dependencies)} deps</span>
    <span class="chip">${compactNumber(counts.dependency_creators)} maintainers</span>
    <span class="chip">${compactNumber(counts.youtubers)} youtubers</span>
  `;
  renderPieChart(data.content_lines?.pie || [], "#contentLinePie", "#contentLineLegend");
  renderList("#codeMetricList", "No code metrics yet.", (data.code?.by_language || []).map((entry) =>
    row(entry.language, `<span class="muted">${compactNumber(entry.lines)} source lines</span>`, [`${Number((entry.lines / Math.max(1, counts.code_lines)) * 100).toFixed(1)}%`])
  ));
  renderList("#codeProjectList", "No project code metrics yet.", (data.code?.by_project || []).map((entry) =>
    row(entry.project, `<span class="muted">${compactNumber(entry.files)} files</span>`, [`${compactNumber(entry.lines)} LOC`])
  ));
  const dependencies = data.dependencies || {};
  renderPagedList("#dependencyList", "No dependency artifacts imported yet.", (dependencies.dependencies || []).map((dep) => {
    const meta = dep.metadata || {};
    const desc = `
      ${escapeHtml(shortText(dep.description || "", 180))}
      <br><span class="muted">${escapeHtml((meta.project_names || []).slice(0, 4).join(" · "))}</span>
    `;
    return row(
      dep.title,
      desc,
      [meta.ecosystem || "dependency", `${compactNumber(meta.project_count || dep.exposure_count)} projects`, meta.github_urls?.length ? "github" : "manifest"],
      () => inspectItem(dep.item_id)
    );
  }), "dependencies", PAGE_SIZE.dependencies);
  renderPagedList("#dependencyCreatorList", "No dependency creators imported yet.", (dependencies.creators || []).map((creator) =>
    row(
      creator.display_name,
      `<span class="muted">${escapeHtml(creator.role_hint || "maintainer")} · ${escapeHtml(creator.contact_types || "contacts pending")}</span>`,
      [creator.creator_type, `${compactNumber(creator.contact_count)} contacts`, creator.crm_status],
      () => inspectCreator(creator)
    )
  ), "dependencyCreators", PAGE_SIZE.dependencyCreators);
  const overlapRows = [
    ...(dependencies.overlaps?.by_name || []).map((overlap) => ({
      title: overlap.display_name,
      desc: `${escapeHtml(overlap.other_creator_type || "")} · ${escapeHtml(overlap.other_source_system || "")}`,
      chips: ["name overlap", `${compactNumber(overlap.other_items)} other items`],
    })),
    ...(dependencies.overlaps?.by_contact || []).map((overlap) => ({
      title: overlap.value,
      desc: `${escapeHtml(overlap.names || "")}<br><span class="muted">${escapeHtml(overlap.sources || "")}</span>`,
      chips: [overlap.contact_type, `${compactNumber(overlap.creators)} creators`],
    })),
  ];
  renderList("#creatorOverlapList", "No dependency/creator overlaps detected yet.", overlapRows.map((entry) => row(entry.title, entry.desc, entry.chips)));
}

async function refreshDependencies() {
  const button = $("#refreshDependencies");
  if (button) {
    button.disabled = true;
    button.textContent = "Reloading...";
  }
  try {
    resetPages(["dependencies", "dependencyCreators"]);
    await Promise.all([loadCreationMetrics(), loadCreators(), loadActorDirectory(), api("/api/stats").then(renderStats)]);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Reload Metrics";
    }
  }
}

async function runContext(query = state.currentQuery) {
  state.currentQuery = query || "AI agents";
  state.searchMode = $("#searchMode")?.value || "hybrid";
  state.contextSource = $("#contextSourceFilter")?.value || "";
  state.contextMedium = $("#contextMediumFilter")?.value || "";
  $("#queryInput").value = state.currentQuery;
  const params = new URLSearchParams({
    q: state.currentQuery,
    limit: "10",
    mode: state.searchMode,
    source_system: state.contextSource,
    medium: state.contextMedium,
    agent_name: $("#agentNameInput")?.value || "codex_ui",
    user_name: $("#userNameInput")?.value || "calder",
    purpose: $("#purposeInput")?.value || "operator context query",
    objective: $("#objectiveInput")?.value || "",
    hapa_priority: $("#hapaPriorityInput")?.value || "",
    protocol: "1",
  });
  const data = await api(`/api/context?${params.toString()}`);
  renderContext(data);
  window.dispatchEvent(new CustomEvent("hapa:context-query", { detail: data }));
  resetPage("items");
  await loadItems();
}

/* Operational state markup (design audit 2026-06-09, dg26-secondbrain-states) */
function opStateHtml(kind, text) {
  const icons = { empty: "◌", loading: "◐", error: "⚠" };
  return `<div class="op-state op-state-${kind}" role="status"><span class="op-state-icon" aria-hidden="true">${icons[kind] || icons.empty}</span><span class="op-state-copy">${escapeHtml(text)}</span></div>`;
}

function renderList(target, emptyText, items) {
  const el = $(target);
  el.innerHTML = "";
  if (!items.length) {
    el.innerHTML = opStateHtml("empty", emptyText);
    return;
  }
  /* Staggered materialize entrance (hapa-transitions vocabulary, dg27-adopt-secondbrain-motion) */
  el.classList.add("hapa-stagger");
  items.forEach((item, i) => {
    item.style.setProperty("--hapa-stagger-i", String(Math.min(i, 12)));
    el.appendChild(item);
  });
}

function exportParams() {
  const format = $("#exportFormat")?.value || "markdown";
  const params = new URLSearchParams({ format });
  const limit = Number($("#exportLimit")?.value || 0);
  const maxTextChars = Number($("#exportMaxTextChars")?.value || 6000);
  const chunkLimit = Number($("#exportChunkLimit")?.value || 0);
  if (limit > 0) params.set("limit", String(limit));
  if (maxTextChars !== 6000) params.set("max_text_chars", String(Math.max(500, maxTextChars)));
  if ($("#exportFullText")?.checked) params.set("full_text", "1");
  if ($("#exportRelations")?.checked) params.set("include_relations", "1");
  if ($("#exportChunks")?.checked) params.set("include_chunks", "1");
  if ($("#exportChunks")?.checked && chunkLimit > 0) params.set("chunk_limit", String(chunkLimit));
  return params;
}

function updateExportPanel() {
  const params = exportParams();
  const format = params.get("format") || "markdown";
  const href = `/api/export/flat?${params.toString()}`;
  const link = $("#exportDownloadLink");
  if (link) {
    link.href = href;
    link.download = `hapa-second-brain-flat.${format === "text" ? "txt" : "md"}`;
    link.textContent = format === "text" ? "Download Text" : "Download Markdown";
  }
  if ($("#exportApiUrl")) $("#exportApiUrl").textContent = `GET ${href}`;
  const cliFlags = [
    "python3 second_brain.py export-flat",
    `--format ${format}`,
    params.has("limit") ? `--limit ${params.get("limit")}` : "",
    params.has("max_text_chars") ? `--max-text-chars ${params.get("max_text_chars")}` : "",
    params.has("full_text") ? "--full-text" : "",
    params.has("include_relations") ? "--include-relations" : "",
    params.has("include_chunks") ? "--include-chunks" : "",
    params.has("chunk_limit") ? `--chunk-limit ${params.get("chunk_limit")}` : "",
  ].filter(Boolean);
  if ($("#exportCliCommand")) $("#exportCliCommand").textContent = cliFlags.join(" ");
}

function renderExportPanel() {
  const stats = state.stats || {};
  const surfaces = [
    ["Articles", stats.articles],
    ["Items", stats.items],
    ["Claims", stats.claims],
    ["AI turns", stats.ai_chat_turns],
    ["Turn cards", stats.hapa_turn_cards],
    ["Topics", stats.topics],
    ["Nodes", stats.hapa_nodes],
    ["Node skills", stats.hapa_node_skills],
    ["Capability bridges", stats.capability_bridges],
    ["Actors", stats.actors],
  ];
  renderList("#exportSurfaceList", "No export surfaces counted yet.", surfaces.map(([label, value]) =>
    row(label, `<span class="muted">${compactNumber(value || 0)} records</span>`, [])
  ));
  updateExportPanel();
}

function resetPage(key) {
  if (Object.prototype.hasOwnProperty.call(state.pages, key)) {
    state.pages[key] = 1;
  }
}

function resetPages(keys) {
  keys.forEach(resetPage);
}

function renderPagedList(target, emptyText, items, pageKey, pageSize = 16) {
  const el = $(target);
  el.innerHTML = "";
  if (!items.length) {
    el.innerHTML = opStateHtml("empty", emptyText);
    return;
  }

  const total = items.length;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  state.pages[pageKey] = Math.min(Math.max(1, state.pages[pageKey] || 1), pageCount);
  const page = state.pages[pageKey];
  const start = (page - 1) * pageSize;
  if (pageCount > 1) {
    const pager = document.createElement("div");
    pager.className = "pager";
    pager.innerHTML = `
      <button type="button" class="pager-prev" ${page === 1 ? "disabled" : ""}>Prev</button>
      <span class="meta">Page ${page} / ${pageCount} · ${compactNumber(total)} rows</span>
      <button type="button" class="pager-next" ${page === pageCount ? "disabled" : ""}>Next</button>
    `;
    pager.querySelector(".pager-prev")?.addEventListener("click", () => {
      state.pages[pageKey] -= 1;
      renderPagedList(target, emptyText, items, pageKey, pageSize);
    });
    pager.querySelector(".pager-next")?.addEventListener("click", () => {
      state.pages[pageKey] += 1;
      renderPagedList(target, emptyText, items, pageKey, pageSize);
    });
    el.appendChild(pager);
  }
  items.slice(start, start + pageSize).forEach((item) => el.appendChild(item));
}

function renderContext(data) {
  const search = data.search || {};
  $("#contextMeta").innerHTML = `
    <span class="chip hot">${escapeHtml(data.mode || "hybrid")}</span>
    <span class="chip">${escapeHtml(search.fts_query || "semantic")}</span>
    <span class="chip">${compactNumber(search.candidate_counts?.item || 0)} items</span>
    <span class="chip">${compactNumber(search.candidate_counts?.chunk || 0)} chunks</span>
  `;
  $("#briefPanel").innerHTML = `<p>${escapeHtml(data.brief || "No brief generated yet.")}</p>`;
  renderProtocol(data.protocol || {});
  renderList("#knowList", "No direct topics found yet.", data.what_i_know.map((topic) =>
    row(topic.label, `<span class="muted">${topic.n} linked items</span>`, ["topic"])
  ));

  renderList("#bodyList", "No bodies of knowledge resolved yet.", (data.knowledge_bodies || []).map((body) =>
    row(
      body.label,
      `<span class="muted">${compactNumber(body.item_count)} items · ${compactNumber(body.evidence_count)} evidence records</span><br>${escapeHtml(shortText(body.description || "", 150))}`,
      [body.body_type, `score ${Number(body.score || 0).toFixed(1)}`].concat((body.media_mix || []).slice(0, 2).map((s) => `${s.source_system}/${s.medium}`))
    )
  ));

  renderList("#howList", "No matching items found yet.", data.how_i_know_it.map((item) =>
    itemRow(
      item,
      escapeHtml(item.creator_display || item.description || item.source_system),
      [item.source_system, item.medium, `score ${Number(item.score || 0).toFixed(1)}`].concat((item.signals || []).slice(0, 2)),
      () => inspectItem(item.item_id)
    )
  ));

  renderList("#skillList", "No skill profile resolved yet.", (data.skills_acquired || []).map((skill) =>
    row(
      skill.label,
      `<span class="muted">${compactNumber(skill.evidence_count)} evidence records · ${compactNumber(skill.artifact_count)} Hapa artifact paths</span><br>${escapeHtml(shortText(skill.summary || "", 150))}`,
      [skill.skill_family, `score ${Number(skill.score || 0).toFixed(1)}`].concat((skill.related_bodies || []).slice(0, 2).map((body) => body.label))
    )
  ));

  renderList("#whereList", "No transcript or text chunks found yet.", (data.where_i_know_it || data.where_i_know_it_from || []).map((chunk) =>
    row(
      chunk.title,
      chunk.snippet || escapeHtml(chunk.claim || chunk.summary || ""),
      [chunk.source_system, "chunk", `score ${Number(chunk.score || 0).toFixed(1)}`],
      () => inspectItem(chunk.item_id)
    )
  ));

  renderList("#skillEvidenceList", "No Hapa skill evidence found yet.", (data.skill_applications || []).map((app) =>
    row(
      app.label,
      `${escapeHtml(shortText(app.evidence_text || app.title || "", 160))}<br><span class="muted">${escapeHtml(app.artifact_path || app.title || app.item_id || "")}</span>`,
      [app.source_system, app.medium, app.signal_type, `weight ${Number(app.weight || 0).toFixed(1)}`],
      () => app.item_id && inspectItem(app.item_id)
    )
  ));

  renderList("#wikiMapList", "No wiki maps found yet.", data.wiki_maps.map((article) =>
    row(article.title, article.snippet || escapeHtml(article.summary || ""), ["wiki", article.article_type, `score ${Number(article.score || 0).toFixed(1)}`], () => inspectArticle(article.slug))
  ));

  renderList("#chatTurnList", "No AI conversation turns found yet.", (data.chat_turns || []).map((turn) =>
    row(
      turn.objective || turn.thread_title || turn.turn_id,
      `${escapeHtml(shortText(turn.model_response_summary || turn.user_excerpt || "", 180))}<br><span class="muted">${escapeHtml(turn.thread_title || "")}</span>`,
      [turn.platform, turn.turn_type, turn.model_slug || turn.thread_model_display || "model", `hapa ${Number(turn.hapa_relevance_score || 0).toFixed(2)}`],
      () => inspectTurn(turn.turn_id)
    )
  ));

  renderList("#claimList", "No extracted claims surfaced for this query yet.", (data.key_claims || []).map((claim) =>
    row(
      shortText(claim.claim_text, 130),
      `${escapeHtml(claim.title || "")}<br><span class="muted">${escapeHtml(claim.chunk_summary || claim.creator_display || "")}</span>`,
      [claim.source_system, claim.medium, claim.claim_type, `score ${Number(claim.score || 0).toFixed(2)}`],
      () => inspectItem(claim.item_id)
    )
  ));

  renderList("#sourceMixList", "No source mix yet.", (data.source_mix || []).map((source) =>
    row(
      `${source.source_system} / ${source.medium}`,
      `<span class="muted">${compactNumber(source.items)} items · ${compactNumber(source.chunks)} chunks · ${compactNumber(source.exposures)} exposures</span>`,
      [source.kind, `rank ${Number(source.avg_relevance || 0).toFixed(2)}`]
    )
  ));

  renderList("#entityList", "No related entities found yet.", (data.related_entities || []).map((entity) =>
    row(
      entity.name,
      `<span class="muted">${escapeHtml(entity.entity_type)} · ${escapeHtml(entity.role)} · ${compactNumber(entity.linked_items)} linked items</span>`,
      String(entity.source_systems || "").split(",").filter(Boolean)
    )
  ));

  renderList("#trailList", "No connection trails found yet.", (data.connection_trails || []).map((trail) =>
    row(
      trail.label,
      (trail.sources || []).map((source) => `${escapeHtml(source.source_system)}/${escapeHtml(source.medium)}: ${compactNumber(source.items)}`).join(" · "),
      [`${compactNumber(trail.total_items)} items`, `${compactNumber(trail.source_count)} sources`]
    )
  ));

  renderList("#exposurePathList", "No exposure paths found yet.", (data.exposure_paths || []).map((path) =>
    row(
      `${path.source_system} · ${path.modality} · ${path.action}`,
      `<span class="muted">${compactNumber(path.events)} events${path.latest ? ` · latest ${escapeHtml(path.latest)}` : ""}</span>`,
      [path.source_system, path.modality, path.action]
    )
  ));
}

function renderProtocol(protocol) {
  const panel = $("#protocolPanel");
  const current = protocol.current_run || {};
  const frame = protocol.bruce_lee_frame || {};
  const pending = protocol.pending_feedback || [];
  state.protocolRunId = current.run_id || null;
  if (!protocol.open_state) {
    panel.innerHTML = `<p class="muted">Continuous sharpening is disabled for this query.</p>`;
    return;
  }
  const pendingHtml = pending.length ? `
    <div class="protocol-status">
      <strong>${pending.length} prior query${pending.length === 1 ? "" : "ies"} awaiting feedback</strong><br>
      ${pending.map((run) => `${escapeHtml(run.query)} · ${escapeHtml(run.objective || run.purpose || "no objective recorded")} · opened ${escapeHtml(run.opened_at || "")}`).join("<br>")}
    </div>
  ` : `<div class="protocol-status">No earlier open query for this agent/user pair.</div>`;
  panel.innerHTML = `
    <div class="rank-line">
      <span class="chip hot">${escapeHtml(protocol.status || "awaiting_feedback")}</span>
      <span class="chip">${escapeHtml(current.agent_name || "agent")}</span>
      <span class="chip">${escapeHtml(current.user_name || "user")}</span>
      <span class="chip">${escapeHtml(current.run_id || "no-run")}</span>
    </div>
    <p class="protocol-status">${escapeHtml(current.result_summary || frame.stance || "Query opened for feedback.")}</p>
    <div class="protocol-grid">
      <div class="protocol-card"><strong>Absorb</strong><p class="row-desc">${escapeHtml(frame.absorb?.guidance || "Keep what serves the objective.")}</p></div>
      <div class="protocol-card"><strong>Discard</strong><p class="row-desc">${escapeHtml(frame.discard?.guidance || "Drop what does not help.")}</p></div>
      <div class="protocol-card"><strong>Add</strong><p class="row-desc">${escapeHtml(frame.add?.guidance || "Add the downstream insight back into Hapa.")}</p></div>
    </div>
    ${pendingHtml}
    <form class="feedback-form" id="feedbackForm">
      <input type="hidden" id="feedbackRunId" value="${escapeHtml(current.run_id || "")}" />
      <div class="feedback-grid">
        <label for="fitScore">Fit
          <select id="fitScore">
            <option value="5">5 Strong</option>
            <option value="4">4 Useful</option>
            <option value="3">3 Partial</option>
            <option value="2">2 Weak</option>
            <option value="1">1 Miss</option>
          </select>
        </label>
        <label for="usefulInput">Useful
          <textarea id="usefulInput" placeholder="What should the system absorb?"></textarea>
        </label>
        <label for="discardedInput">Discard
          <textarea id="discardedInput" placeholder="What was noise, weak, or stale?"></textarea>
        </label>
      </div>
      <div class="feedback-grid">
        <label for="addedInput">Add
          <textarea id="addedInput" placeholder="What new relationship or understanding should persist?"></textarea>
        </label>
        <label for="benefitInput">Benefit
          <textarea id="benefitInput" placeholder="What did this query enable?"></textarea>
        </label>
        <label for="improvementInput">Improve
          <textarea id="improvementInput" placeholder="What should sharpen next time?"></textarea>
        </label>
      </div>
      <label for="continuingBenefitInput">Continuing Benefit
        <textarea id="continuingBenefitInput" placeholder="What remains useful after this query?"></textarea>
      </label>
      <button type="submit">Send Feedback</button>
      <p class="muted" id="feedbackStatus"></p>
    </form>
  `;
  $("#feedbackForm")?.addEventListener("submit", submitProtocolFeedback);
}

async function submitProtocolFeedback(event) {
  event.preventDefault();
  const runId = $("#feedbackRunId")?.value || state.protocolRunId;
  if (!runId) return;
  const payload = {
    run_id: runId,
    agent_name: $("#agentNameInput")?.value || "codex_ui",
    user_name: $("#userNameInput")?.value || "calder",
    result_fit_score: $("#fitScore")?.value || "5",
    useful: lineList($("#usefulInput")?.value || ""),
    discarded: lineList($("#discardedInput")?.value || ""),
    added: lineList($("#addedInput")?.value || ""),
    benefit: $("#benefitInput")?.value || "",
    continuing_benefit: $("#continuingBenefitInput")?.value || "",
    improvement: $("#improvementInput")?.value || "",
  };
  const status = $("#feedbackStatus");
  status.textContent = "Sending feedback...";
  try {
    await api("/api/sharpening/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    status.textContent = "Feedback recorded. This run is closed.";
    await runContext(state.currentQuery);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadItems() {
  const medium = $("#mediumFilter").value;
  const source = $("#sourceFilter").value;
  const q = $("#queryInput").value || "";
  const data = await api(`/api/items?q=${encodeURIComponent(q)}&medium=${encodeURIComponent(medium)}&source_system=${encodeURIComponent(source)}&limit=80`);
  renderPagedList("#itemList", "No items match the current filters.", data.items.map((item) =>
    itemRow(
      item,
      escapeHtml(item.creator_display || item.description || item.source_system),
      [item.source_system, item.medium, item.kind],
      () => inspectItem(item.item_id)
    )
  ), "items", PAGE_SIZE.items);
}

async function inspectItem(itemId) {
  const data = await api(`/api/items/${encodeURIComponent(itemId)}`);
  state.selectedItem = data;
  const chunks = data.chunks || [];
  const bodies = data.knowledge_bodies || [];
  const skills = data.skills || [];
  const attributions = data.attributions || [];
  const actorMemory = data.actor_memory || [];
  const timelineEvents = data.timeline_events || [];
  const mediaHtml = itemVideoEmbed(data);
  $("#itemInspector").innerHTML = `
    <p class="panel-title">Inspector</p>
    <h2>${escapeHtml(data.title)}</h2>
    <p class="muted">${escapeHtml(data.creator_display || data.source_system)} · ${escapeHtml(data.medium)} · ${escapeHtml(data.kind)}</p>
    ${mediaHtml}
    <div class="rank-line">
      <span class="chip hot">rank ${Number(data.rank?.personal_relevance || 0).toFixed(2)}</span>
      <span class="chip">${compactNumber(data.rank?.chunk_count || chunks.length)} chunks</span>
      <span class="chip">${compactNumber(data.rank?.text_char_count || 0)} chars</span>
    </div>
    <div class="chips">${(data.topics || []).slice(0, 14).map((t) => `<span class="chip">${escapeHtml(t.label)}</span>`).join("")}</div>
    <h3>Provenance</h3>
    <p class="row-desc">Source: ${escapeHtml(data.source_system)} · External ID: ${escapeHtml(data.external_id)} · Exposures: ${data.exposure_count || 0}</p>
    <h3>Actor Attribution</h3>
    ${attributions.slice(0, 12).map((attr) => `<p class="row-desc">${escapeHtml(attr.role)} · ${escapeHtml(attr.display_name)} · ${escapeHtml(attr.actor_type)} · ${escapeHtml(attr.relation || "")}</p>`).join("") || "<p class=\"muted\">No actor attribution for this item yet.</p>"}
    <h3>Actor Memory</h3>
    ${actorMemory.slice(0, 10).map((memory) => `<p class="row-desc">${escapeHtml(memory.display_name)} · ${escapeHtml(memory.memory_state)} · ${escapeHtml(memory.residency)} · ${escapeHtml(memory.consumed_via || "")}</p>`).join("") || "<p class=\"muted\">No actor memory state for this item yet.</p>"}
    <h3>Timeline</h3>
    ${timelineEvents.slice(0, 10).map((event) => `<p class="row-desc">${escapeHtml(event.event_type)} · ${escapeHtml(formatDate(event.event_at))} · ${escapeHtml(event.actor_alias || "")}${event.related_actor_alias ? ` -> ${escapeHtml(event.related_actor_alias)}` : ""} · ${escapeHtml(event.event_action || "")}</p>`).join("") || "<p class=\"muted\">No timeline events for this item yet.</p>"}
    <h3>Knowledge Bodies</h3>
    ${bodies.slice(0, 8).map((body) => `<p class="row-desc">${escapeHtml(body.label)} · ${escapeHtml(body.body_type)} · weight ${Number(body.weight || 0).toFixed(2)}</p>`).join("") || "<p class=\"muted\">No body evidence for this item yet.</p>"}
    <h3>Skill Evidence</h3>
    ${skills.slice(0, 8).map((skill) => `<p class="row-desc">${escapeHtml(skill.label)} · ${escapeHtml(skill.signal_type)} · ${escapeHtml(shortText(skill.evidence_text || skill.artifact_path || "", 140))}</p>`).join("") || "<p class=\"muted\">No skill evidence for this item yet.</p>"}
    <h3>Claims</h3>
    ${(data.claims || []).slice(0, 6).map((claim) => `<p class="row-desc">${escapeHtml(claim.claim_text)}</p>`).join("") || "<p class=\"muted\">No extracted claims for this item yet.</p>"}
    <h3>Recent Exposure</h3>
    ${(data.exposures || []).slice(0, 8).map((e) => `<p class="row-desc">${escapeHtml(e.action)} / ${escapeHtml(e.modality)} · ${escapeHtml(e.happened_at || e.happened_at_raw || "")}</p>`).join("")}
    <h3>Text Evidence</h3>
    ${chunks.map((chunk) => `<div class="row-desc evidence"><strong>#${chunk.seq}</strong> ${escapeHtml(chunk.claim || chunk.summary || chunk.text)}</div>`).join("") || "<p class=\"muted\">No text chunks for this item.</p>"}
  `;
  activate("items");
}

async function loadTopics() {
  const [data, groups] = await Promise.all([
    api("/api/topics?limit=300"),
    api("/api/topic-groups?limit=24"),
  ]);
  const counts = data.counts || {};
  const groupCounts = groups.counts || {};
  $("#topicMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.topic_profiles)} profiled</span>
    <span class="chip">${compactNumber(counts.skill_topic_links)} skill links</span>
    <span class="chip">${compactNumber(counts.skills)} master skills</span>
    <span class="chip">${compactNumber(groupCounts.topic_groups)} groups</span>
  `;
  renderTopicGroups(groups);
  $("#topicGrid").innerHTML = data.topics.map((topic) => `
    <div class="topic">
      <strong>${escapeHtml(topic.label)}</strong>
      <p>${escapeHtml(shortText(topic.definition || topic.description || "", 34))}</p>
      <p class="muted">${compactNumber(topic.item_count)} items · ${compactNumber(topic.skill_count || topic.linked_skill_count || 0)} master skills · ${escapeHtml(topic.topic_type || "topic")}</p>
      <div class="chips">
        ${(topic.groups || []).slice(0, 2).map((group) => `<button type="button" class="chip topic-group-chip" data-topic-group="${escapeHtml(group.slug)}">${escapeHtml(group.short_label || group.label || "")}</button>`).join("")}
        ${(topic.top_skills || []).slice(0, 3).map((skill) => `<span class="chip">${escapeHtml(skill.skill_label || skill.label || "")}</span>`).join("")}
      </div>
    </div>
  `).join("");
  $$("#topicGrid [data-topic-group]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      inspectTopicGroup(button.dataset.topicGroup);
    });
  });
}

function renderTopicGroups(data) {
  const groups = data.groups || [];
  if (!groups.length) {
    $("#topicGroupGrid").innerHTML = `<p class="muted">No topic groups built yet.</p>`;
    return;
  }
  const selectedSlug = state.selectedTopicGroup || data.selected?.slug || groups[0]?.slug || "";
  state.selectedTopicGroup = selectedSlug;
  $("#topicGroupGrid").innerHTML = groups.map((group) => `
    <article class="topic-group-card ${group.slug === selectedSlug ? "active" : ""}" data-topic-group="${escapeHtml(group.slug)}" style="--group-color:${escapeHtml(group.color || "#22d3ee")}">
      ${group.thumbnail_url ? `<img src="${escapeHtml(group.thumbnail_url)}" alt="" loading="lazy" />` : ""}
      <div class="topic-group-card-body">
        <p class="eyebrow">${compactNumber(group.linked_topic_count || group.member_count)} tags · ${compactNumber(group.item_count)} items</p>
        <h3>${escapeHtml(group.label)}</h3>
        <p>${escapeHtml(shortText(group.definition || "", 120))}</p>
        <div class="chips">
          <span class="chip hot">${compactNumber(group.skill_count)} master skills</span>
          <span class="chip">${compactNumber(group.source_count)} sources</span>
        </div>
      </div>
    </article>
  `).join("");
  $$("#topicGroupGrid [data-topic-group]").forEach((card) => {
    card.addEventListener("click", () => inspectTopicGroup(card.dataset.topicGroup));
  });
  if (data.selected?.slug === selectedSlug) {
    renderTopicGroupLanding(data);
  } else {
    inspectTopicGroup(selectedSlug);
  }
}

async function inspectTopicGroup(slug) {
  if (!slug) return;
  state.selectedTopicGroup = slug;
  const data = await api(`/api/topic-groups/${encodeURIComponent(slug)}?limit=90`);
  renderTopicGroupLanding(data);
  $$("#topicGroupGrid [data-topic-group]").forEach((card) => card.classList.toggle("active", card.dataset.topicGroup === slug));
  activate("topics");
}

function miniRows(items, emptyText, mapper) {
  if (!items?.length) return opStateHtml("empty", emptyText);
  return items.map(mapper).join("");
}

function renderTopicGroupLanding(data) {
  const group = data.selected || {};
  const members = data.members || [];
  const items = data.items || [];
  const skills = data.skills || [];
  const articles = data.articles || [];
  const connections = data.connections || [];
  $("#topicGroupLanding").innerHTML = `
    <div class="topic-hero">
      ${group.hero_image_url ? `<img src="${escapeHtml(group.hero_image_url)}" alt="" loading="lazy" />` : ""}
      <p class="eyebrow">CATEGORY LANDING PAGE</p>
      <h3>${escapeHtml(group.label || "Topic Group")}</h3>
      <p>${escapeHtml(group.definition || "")}</p>
      <div class="chips">
        <span class="chip hot">${compactNumber(group.member_count || group.linked_topic_count)} tags</span>
        <span class="chip">${compactNumber(group.item_count)} items</span>
        <span class="chip">${compactNumber(group.skill_count)} master skills</span>
        <span class="chip">${compactNumber(group.evidence_count)} evidence</span>
      </div>
    </div>
    <div class="topic-landing-grid">
      <section>
        <p class="panel-title">Definition + Routing</p>
        <p class="row-desc">${escapeHtml(group.scope_note || "")}</p>
        <h3>Member Tags</h3>
        <div class="chips">
          ${members.slice(0, 48).map((member) => `<span class="chip" title="${escapeHtml((member.match_terms || []).join(", "))}">${escapeHtml(member.label)}</span>`).join("")}
        </div>
        <h3>Source Items</h3>
        <div class="topic-mini-list">
          ${miniRows(items, "No source items mapped yet.", (item) => `
            <div class="topic-mini-row interactive" role="button" tabindex="0" data-item-id="${escapeHtml(item.item_id)}">
              <strong>${escapeHtml(item.title)}</strong>
              <p>${escapeHtml(item.creator_display || item.source_system)} · ${escapeHtml(item.medium)} · ${compactNumber(item.exposure_count)} exposures</p>
            </div>
          `)}
        </div>
      </section>
      <section>
        <p class="panel-title">Linked Skills</p>
        <div class="topic-mini-list">
          ${miniRows(skills, "No linked skills yet.", (skill) => `
            <div class="topic-mini-row">
              <strong>${escapeHtml(skill.label)}</strong>
              <p>${escapeHtml(skill.skill_family)} · score ${Number(skill.topic_score || skill.score || 0).toFixed(1)} · ${compactNumber(skill.topic_count)} tags</p>
            </div>
          `)}
        </div>
        <h3>Wiki Pages</h3>
        <div class="topic-mini-list">
          ${miniRows(articles, "No wiki pages linked yet.", (article) => `
            <div class="topic-mini-row interactive" role="button" tabindex="0" data-article-slug="${escapeHtml(article.slug)}">
              <strong>${escapeHtml(article.title)}</strong>
              <p>${escapeHtml(article.article_type)} · ${escapeHtml(shortText(article.summary || "", 90))}</p>
            </div>
          `)}
        </div>
        <h3>Connection Trails</h3>
        <div class="topic-mini-list">
          ${miniRows(connections, "No connection trails yet.", (connection) => `
            <div class="topic-mini-row">
              <strong>${escapeHtml(connection.subject_label)} -> ${escapeHtml(connection.object_label)}</strong>
              <p>${escapeHtml(connection.relation_type)} · score ${Number(connection.score || 0).toFixed(1)}</p>
            </div>
          `)}
        </div>
      </section>
    </div>
  `;
  $$("#topicGroupLanding [data-item-id]").forEach((row) => row.addEventListener("click", () => inspectItem(row.dataset.itemId)));
  $$("#topicGroupLanding [data-article-slug]").forEach((row) => row.addEventListener("click", () => inspectArticle(row.dataset.articleSlug)));
}

async function refreshTopicGroups() {
  const button = $("#refreshTopicGroups");
  const previous = button?.textContent || "Refresh Groups";
  if (button) {
    button.disabled = true;
    button.textContent = "Refreshing...";
  }
  try {
    await api("/api/topic-groups/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    await loadTopics();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = previous;
    }
  }
}

async function loadEcosystemMap() {
  const data = await api("/api/ecosystem-map?limit=180");
  const counts = data.counts || {};
  $("#connectionMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.connections)} links</span>
    <span class="chip">${compactNumber(counts.nodes)} nodes</span>
    <span class="chip">${compactNumber(counts.node_skills)} node capabilities</span>
    <span class="chip">${compactNumber(counts.cards)} cards</span>
  `;
  $("#connectionGrid").innerHTML = (data.connections || []).slice(0, 180).map((connection) => `
    <div class="connection-card">
      <div class="connection-route">
        <span>${escapeHtml(connection.subject_label)}</span>
        <span>${escapeHtml(connection.object_label)}</span>
      </div>
      <p>${escapeHtml(shortText(connection.explanation || "", 260))}</p>
      <div class="chips">
        <span class="chip hot">${escapeHtml(connection.relation_type || "relation")}</span>
        <span class="chip">score ${Number(connection.score || 0).toFixed(1)}</span>
        <span class="chip">${compactNumber(connection.evidence_count)} evidence</span>
      </div>
    </div>
  `).join("");
  renderList("#nodeList", "No Hapa nodes mapped yet.", (data.nodes || []).slice(0, 36).map((node) =>
    row(
      node.label,
      `${escapeHtml(shortText(node.description || "", 150))}<br><span class="muted">${compactNumber(node.connection_count)} connections · ${escapeHtml(node.source_path || "")}</span>`,
      [node.node_type, `score ${Number(node.score || 0).toFixed(1)}`]
    )
  ));
  $("#nodeSkillGrid").innerHTML = (data.node_skills || []).slice(0, 80).map((skill) => `
    <div class="node-skill-card">
      <div class="connection-route">
        <span>${escapeHtml(skill.node_label || "Hapa Node")}</span>
        <span>${escapeHtml(skill.label)}</span>
      </div>
      <p>${escapeHtml(shortText(skill.description || "", 260))}</p>
      <div class="chips">
        <span class="chip hot">${escapeHtml(skill.mode || "node_skill")}</span>
        <span class="chip">score ${Number(skill.score || 0).toFixed(1)}</span>
        <span class="chip">${compactNumber(skill.general_skill_count)} master skills</span>
        <span class="chip">${compactNumber(skill.topic_count)} topics</span>
      </div>
      <div class="chips">${(skill.connected_general_skills || []).slice(0, 3).map((item) => `<span class="chip">${escapeHtml(item.label || "")}</span>`).join("")}</div>
    </div>
  `).join("");
  renderList("#relationList", "No relation families mapped yet.", (data.relation_counts || []).map((relation) =>
    row(
      relation.relation_type,
      `<span class="muted">${compactNumber(relation.n)} links · avg score ${Number(relation.avg_score || 0).toFixed(1)}</span>`,
      ["relation"]
    )
  ));
}

function nodeCapabilityImage(url, styleSeed) {
  return escapeHtml(url || styleSeed || "/generated/node-assets/hapa-node-capability-style-seed.png");
}

function normalizeNodeCapabilityTargetType(targetType) {
  if (targetType === "node" || targetType === "hapa_node") return "hapa_node";
  if (targetType === "capability" || targetType === "node_capability" || targetType === "node_skill") return "node_skill";
  if (targetType === "general_skill" || targetType === "skill") return "skill";
  return targetType || "";
}

function nodeCapabilityTargetLabel(targetType) {
  const type = normalizeNodeCapabilityTargetType(targetType);
  if (type === "hapa_node") return "Hapa Node";
  if (type === "node_skill") return "Node Capability";
  if (type === "skill") return "General Skill";
  return "Registry Card";
}

function nodeCapabilityItemId(item, targetType) {
  const type = normalizeNodeCapabilityTargetType(targetType);
  if (type === "hapa_node") return item?.node_id;
  if (type === "node_skill") return item?.node_skill_id;
  if (type === "skill") return item?.skill_id;
  return item?.id || item?.target_id;
}

function findNodeCapabilitySelection(id, targetType, data = state.nodeCapabilityData) {
  if (!id || !data) return null;
  const type = normalizeNodeCapabilityTargetType(targetType);
  const lookups = {
    hapa_node: data.nodes || [],
    node_skill: data.capabilities || [],
    skill: data.skills || [],
  };
  const lists = type ? [[type, lookups[type] || []]] : Object.entries(lookups);
  for (const [candidateType, list] of lists) {
    const item = list.find((entry) => nodeCapabilityItemId(entry, candidateType) === id || entry.target_id === id);
    if (item) {
      return { id: nodeCapabilityItemId(item, candidateType), target_type: candidateType, item };
    }
  }
  return null;
}

function defaultNodeCapabilitySelection(data = state.nodeCapabilityData) {
  if (!data) return null;
  const candidates = [
    ["hapa_node", data.nodes || []],
    ["node_skill", data.capabilities || []],
    ["skill", data.skills || []],
  ];
  for (const [targetType, list] of candidates) {
    if (list.length) {
      const item = list[0];
      return { id: nodeCapabilityItemId(item, targetType), target_type: targetType, item };
    }
  }
  return null;
}

function nodeCapabilityFieldLabel(key) {
  return key.replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

function nodeCapabilityFieldValue(key, value) {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "number") {
    if (key.includes("score")) return value.toFixed(1);
    if (key.includes("hour")) return compactHours(value);
    return compactNumber(value);
  }
  if (key.endsWith("_at") || key.includes("date")) return formatDateTime(value);
  return shortText(String(value), 320);
}

function nodeCapabilityKanbanAction(item, targetType) {
  const type = normalizeNodeCapabilityTargetType(targetType);
  if (type === "skill" || !item?.kanban_url) return "";
  const project = item.kanban_project_id || "node board";
  return `<a class="kanban-action" href="${escapeHtml(item.kanban_url)}" target="_blank" rel="noreferrer">Open Kanban board <span>${escapeHtml(project)}</span></a>`;
}

function nodeCapabilityFieldGrid(item) {
  const skip = new Set([
    "description",
    "summary",
    "node_description",
    "prompt_text",
    "practice_steps",
    "success_signals",
    "connected_general_skills",
    "connected_bodies",
    "connected_topics",
    "connected_cards",
  ]);
  const entries = Object.entries(item || {}).filter(([key, value]) => {
    if (skip.has(key)) return false;
    if (Array.isArray(value) || typeof value === "object") return false;
    return value !== null && value !== undefined && value !== "";
  });
  if (!entries.length) return "";
  return `
    <div class="node-capability-detail-fields">
      ${entries.map(([key, value]) => `
        <div>
          <span>${escapeHtml(nodeCapabilityFieldLabel(key))}</span>
          <strong>${escapeHtml(nodeCapabilityFieldValue(key, value))}</strong>
        </div>
      `).join("")}
    </div>
  `;
}

function nodeCapabilityTextList(title, items) {
  const list = (items || []).filter(Boolean);
  if (!list.length) return "";
  return `
    <div class="node-capability-detail-related-block">
      <h4>${escapeHtml(title)}</h4>
      <ul>
        ${list.map((item) => `<li><strong>${escapeHtml(item)}</strong></li>`).join("")}
      </ul>
    </div>
  `;
}

function nodeCapabilityRelatedList(title, items) {
  const list = (items || []).filter(Boolean);
  if (!list.length) return "";
  const visible = list.slice(0, 18);
  const hidden = Math.max(0, list.length - visible.length);
  return `
    <div class="node-capability-detail-related-block">
      <h4>${escapeHtml(title)}${hidden ? ` <span>${compactNumber(hidden)} more</span>` : ""}</h4>
      <ul>
        ${visible.map((item) => {
          const label = item.label || item.title || item.skill_id || item.body_id || item.topic_id || item.card_id || item.id || "Linked record";
          const chips = [
            item.skill_family,
            item.source || item.medium,
            item.score ? `score ${Number(item.score || 0).toFixed(1)}` : "",
            item.evidence_count ? `${compactNumber(item.evidence_count)} evidence` : "",
            Array.isArray(item.via) && item.via.length ? item.via.slice(0, 2).join(" + ") : "",
          ].filter(Boolean);
          return `
            <li>
              <strong>${escapeHtml(label)}</strong>
              ${chips.length ? `<div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>` : ""}
            </li>
          `;
        }).join("")}
      </ul>
    </div>
  `;
}

function renderNodeCapabilityDetail(selection) {
  const detail = $("#nodeCapabilityDetail");
  if (!detail) return;
  if (!selection?.item) {
    detail.innerHTML = "<p class=\"muted\">Select a Hapa node, node capability, or General Skill to inspect the complete card.</p>";
    return;
  }

  const item = selection.item;
  const targetType = normalizeNodeCapabilityTargetType(selection.target_type);
  const styleSeed = state.nodeCapabilityData?.style_seed || "/generated/node-assets/hapa-node-capability-style-seed.png";
  const image = nodeCapabilityImage(item.image_url || item.thumbnail_url, styleSeed);
  const title = item.label || item.node_label || item.node_skill_id || item.node_id || item.skill_id || "Selected card";
  const body = item.description || item.summary || item.node_description || "";
  const secondary = item.node_description && item.node_description !== body ? item.node_description : "";
  const prompt = item.prompt_text || "";
  const chips = [
    nodeCapabilityTargetLabel(targetType),
    item.skill_family,
    item.node_type,
    item.mode,
    item.generation_status,
    item.score ? `score ${Number(item.score || 0).toFixed(1)}` : "",
  ].filter(Boolean);
  detail.innerHTML = `
    <div class="node-capability-detail-hero ${targetType}">
      <img src="${image}" alt="" />
      <div>
        <div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
        <h3>${escapeHtml(title)}</h3>
        ${item.node_label && targetType !== "hapa_node" ? `<p class="muted">${escapeHtml(item.node_label)}</p>` : ""}
        <div class="node-capability-detail-actions">
          ${nodeCapabilityKanbanAction(item, targetType)}
          ${item.image_url ? `<a href="${escapeHtml(item.image_url)}" target="_blank" rel="noreferrer">Open generated image</a>` : ""}
          ${item.source_path ? `<span>${escapeHtml(item.source_path)}</span>` : ""}
        </div>
      </div>
    </div>
    ${nodeCapabilityFieldGrid(item)}
    ${body ? `
      <div class="node-capability-detail-copy">
        <h4>${targetType === "skill" ? "Summary" : "Description"}</h4>
        <pre>${escapeHtml(body)}</pre>
      </div>
    ` : ""}
    ${secondary ? `
      <div class="node-capability-detail-copy">
        <h4>Node Context</h4>
        <pre>${escapeHtml(secondary)}</pre>
      </div>
    ` : ""}
    <div class="node-capability-detail-related">
      ${nodeCapabilityTextList("Practice Steps", item.practice_steps)}
      ${nodeCapabilityTextList("Success Signals", item.success_signals)}
      ${nodeCapabilityRelatedList("Connected General Skills", item.connected_general_skills)}
      ${nodeCapabilityRelatedList("Connected Bodies", item.connected_bodies)}
      ${nodeCapabilityRelatedList("Connected Topics", item.connected_topics)}
      ${nodeCapabilityRelatedList("Connected Cards", item.connected_cards)}
    </div>
    ${prompt ? `
      <div class="node-capability-detail-prompt">
        <h4>GPT Image Prompt</h4>
        <pre>${escapeHtml(prompt)}</pre>
      </div>
    ` : ""}
  `;
}

function markNodeCapabilitySelection() {
  const selection = state.nodeCapabilitySelection;
  $$(".node-capability-card, .node-capability-timeline-row").forEach((el) => {
    const active = Boolean(selection?.id && el.dataset.ncsId === selection.id && normalizeNodeCapabilityTargetType(el.dataset.ncsType) === selection.target_type);
    el.classList.toggle("selected", active);
    el.setAttribute("aria-selected", active ? "true" : "false");
  });
}

function selectNodeCapabilityItem(id, targetType) {
  const selection = findNodeCapabilitySelection(id, targetType);
  if (!selection) return;
  state.nodeCapabilitySelection = { id: selection.id, target_type: selection.target_type };
  renderNodeCapabilityDetail(selection);
  markNodeCapabilitySelection();
}

function nodeCapabilityCard(item, type, styleSeed) {
  const isNode = type === "node";
  const isSkill = type === "skill";
  const title = item.label || item.node_label || item.node_skill_id || item.node_id || item.skill_id;
  const image = nodeCapabilityImage(item.image_url || item.thumbnail_url, styleSeed);
  const desc = isSkill ? item.summary : isNode ? item.description : item.description || item.node_description;
  const chips = isSkill
    ? [
        item.skill_family,
        `${compactNumber(item.linked_capability_count)} caps`,
        `${compactNumber(item.linked_node_count)} nodes`,
        `${compactNumber(item.turn_count)} turns`,
        `${compactNumber(item.evidence_count)} evidence`,
        item.generation_status || "queued",
      ].filter(Boolean)
    : [
        isNode ? item.node_type : item.mode,
        isNode ? `${compactNumber(item.capability_count)} caps` : item.skill_family,
        `${compactNumber(item.turn_count)} turns`,
        `${compactNumber(item.learning_execution_words)} words`,
        item.learning_hours ? compactHours(item.learning_hours) : "",
        item.code_lines ? `${compactNumber(item.code_lines)} LOC` : "",
        item.generation_status || "queued",
      ].filter(Boolean);
  const targetId = isSkill ? item.skill_id : isNode ? item.node_id : item.node_skill_id;
  const targetType = isSkill ? "skill" : isNode ? "hapa_node" : "node_skill";
  const el = document.createElement("article");
  el.className = `node-capability-card ${isSkill ? "skill" : isNode ? "node" : "capability"}`;
  el.tabIndex = 0;
  el.dataset.ncsId = targetId;
  el.dataset.ncsType = targetType;
  el.setAttribute("role", "button");
  el.setAttribute("aria-label", `Inspect ${title || "card"}`);
  el.innerHTML = `
    <img src="${image}" alt="" loading="lazy" />
    <div class="node-capability-card-body">
      <div class="node-capability-card-title">
        <strong>${escapeHtml(title)}</strong>
        ${isSkill ? `<span>${escapeHtml(item.skill_family || "general skill")}</span>` : !isNode ? `<span>${escapeHtml(item.node_label || "Hapa Node")}</span>` : ""}
      </div>
      <p>${escapeHtml(shortText(desc || "", 190))}</p>
      <div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
      <details>
        <summary>GPT Image prompt</summary>
        <p>${escapeHtml(shortText(item.prompt_text || "Visual prompt pending.", 460))}</p>
      </details>
    </div>
  `;
  const select = () => window.dispatchEvent(new CustomEvent("hapa:ncs-select", { detail: { id: targetId, target_type: targetType } }));
  el.addEventListener("click", select);
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select();
    }
  });
  return el;
}

function nodeCapabilityTimelineRow(item, styleSeed) {
  const el = document.createElement("div");
  const targetType = normalizeNodeCapabilityTargetType(item.target_type);
  el.className = `node-capability-timeline-row ${targetType === "hapa_node" ? "node" : "capability"}`;
  el.tabIndex = 0;
  el.dataset.ncsId = item.target_id || "";
  el.dataset.ncsType = targetType;
  el.setAttribute("role", "button");
  el.setAttribute("aria-label", `Inspect ${item.label || "timeline card"}`);
  const image = nodeCapabilityImage(item.image_url, styleSeed);
  const chips = [
    targetType === "hapa_node" ? "node created" : "capability added",
    item.mode || "",
    `${compactNumber(item.turn_count)} turns`,
    `${compactNumber(item.learning_execution_words)} words`,
    item.learning_hours ? compactHours(item.learning_hours) : "",
    item.code_lines ? `${compactNumber(item.code_lines)} LOC` : "",
  ].filter(Boolean);
  el.innerHTML = `
    <img src="${image}" alt="" loading="lazy" />
    <div>
      <span class="timeline-date">${escapeHtml(formatDate(item.event_at))}</span>
      <strong>${escapeHtml(item.label || "Hapa event")}</strong>
      <p>${escapeHtml(item.node_label || "")}</p>
      <div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
    </div>
  `;
  const select = () => window.dispatchEvent(new CustomEvent("hapa:ncs-select", { detail: { id: item.target_id, target_type: targetType } }));
  el.addEventListener("click", select);
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select();
    }
  });
  return el;
}

function renderNodeCapabilityHistogram(data) {
  const buckets = (data.effort_histogram || []).slice(-42);
  const maxWords = Math.max(1, ...buckets.map((bucket) => Number(bucket.learning_execution_words || 0)));
  const maxEvents = Math.max(1, ...buckets.map((bucket) => Number(bucket.nodes || 0) + Number(bucket.capabilities || 0)));
  $("#nodeCapabilityHistogram").innerHTML = buckets.map((bucket) => {
    const wordsPct = Math.max(2, (Number(bucket.learning_execution_words || 0) / maxWords) * 100);
    const eventsPct = Math.max(2, ((Number(bucket.nodes || 0) + Number(bucket.capabilities || 0)) / maxEvents) * 100);
    return `
      <div class="node-capability-histogram-row">
        <span>${escapeHtml(bucket.bucket)}</span>
        <div class="node-capability-histogram-bars">
          <i class="effort" style="width:${wordsPct}%"></i>
          <i class="events" style="width:${eventsPct}%"></i>
        </div>
        <strong>${compactNumber(bucket.learning_execution_words)} words</strong>
        <em>${compactNumber(bucket.nodes)} nodes · ${compactNumber(bucket.capabilities)} caps · ${compactNumber(bucket.turns)} turns</em>
      </div>
    `;
  }).join("") || "<p class=\"muted\">No node/capability histogram yet.</p>";
}

async function loadNodeCapabilitySkills() {
  state.nodeCapabilityQuery = $("#nodeCapabilityQueryInput")?.value || "";
  state.nodeCapabilityMode = $("#nodeCapabilityModeFilter")?.value || "";
  const params = new URLSearchParams({
    q: state.nodeCapabilityQuery,
    mode: state.nodeCapabilityMode,
    limit: "220",
  });
  const data = await api(`/api/node-capability-skills?${params.toString()}`);
  renderNodeCapabilitySkills(data);
}

function renderNodeCapabilitySkills(data) {
  state.nodeCapabilityData = data;
  const counts = data.counts || {};
  const styleSeed = data.style_seed || "/generated/node-assets/hapa-node-capability-style-seed.png";
  $("#nodeCapabilityMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.nodes)} nodes</span>
    <span class="chip hot">${compactNumber(counts.capabilities)} capabilities</span>
    <span class="chip">${compactNumber(counts.skills)} master skills</span>
    <span class="chip">${compactNumber(counts.visual_assets)} visual slots</span>
    <span class="chip">${compactNumber(counts.generated_assets)} generated</span>
    <span class="chip">${compactNumber(counts.queued_assets)} queued</span>
  `;
  const seed = $("#nodeCapabilitySeed");
  if (seed) seed.src = styleSeed;
  $("#nodeCapabilityBrief").innerHTML = `
    <p>${escapeHtml(data.summary || "Nodes, capabilities, and skills are ready.")}</p>
    <div class="metric-grid compact">
      <div class="metric-tile"><span>Turn Bridges</span><strong>${compactNumber(counts.turn_bridges)}</strong></div>
      <div class="metric-tile"><span>Bridge Edges</span><strong>${compactNumber(counts.capability_bridges)}</strong></div>
      <div class="metric-tile"><span>Node LOC</span><strong>${compactNumber(counts.node_code_lines)}</strong></div>
      <div class="metric-tile"><span>Generated</span><strong>${compactNumber(counts.generated_assets)}</strong></div>
    </div>
  `;
  renderPagedList(
    "#nodeCapabilityTimeline",
    "No node or capability timeline entries yet.",
    (data.timeline || []).map((item) => nodeCapabilityTimelineRow(item, styleSeed)),
    "nodeCapabilityTimeline",
    PAGE_SIZE.nodeCapabilityTimeline
  );
  renderNodeCapabilityHistogram(data);
  renderPagedList(
    "#nodeCapabilityNodeList",
    "No Hapa nodes found.",
    (data.nodes || []).map((node) => nodeCapabilityCard(node, "node", styleSeed)),
    "nodeCapabilityNodes",
    PAGE_SIZE.nodeCapabilityNodes
  );
  renderPagedList(
    "#nodeCapabilityCapabilityList",
    "No node capabilities found.",
    (data.capabilities || []).map((capability) => nodeCapabilityCard(capability, "capability", styleSeed)),
    "nodeCapabilityCaps",
    PAGE_SIZE.nodeCapabilityCaps
  );
  renderPagedList(
    "#nodeCapabilitySkillList",
    "No linked general skills found.",
    (data.skills || []).map((skill) => nodeCapabilityCard(skill, "skill", styleSeed)),
    "nodeCapabilitySkills",
    PAGE_SIZE.nodeCapabilitySkills
  );
  renderPagedList(
    "#nodeCapabilityAssetList",
    "No visual asset records yet.",
    (data.asset_counts || []).map((asset) =>
      row(
        `${asset.target_type} / ${asset.asset_role}`,
        `<span class="muted">${escapeHtml(asset.generation_status || "queued")}</span>`,
        [`${compactNumber(asset.n)} assets`]
      )
    ),
    "nodeCapabilityAssets",
    PAGE_SIZE.nodeCapabilityAssets
  );
  const previousSelection = state.nodeCapabilitySelection;
  const selection = findNodeCapabilitySelection(previousSelection?.id, previousSelection?.target_type, data) || defaultNodeCapabilitySelection(data);
  if (selection) {
    state.nodeCapabilitySelection = { id: selection.id, target_type: selection.target_type };
    renderNodeCapabilityDetail(selection);
  } else {
    state.nodeCapabilitySelection = null;
    renderNodeCapabilityDetail(null);
  }
  markNodeCapabilitySelection();
  window.dispatchEvent(new CustomEvent("hapa:ncs-data", { detail: data }));
}

async function refreshNodeVisuals() {
  const button = $("#refreshNodeVisuals");
  const status = $("#nodeCapabilityStatus");
  if (button) {
    button.disabled = true;
    button.textContent = "Refreshing...";
  }
  if (status) status.textContent = "Updating asset slots.";
  try {
    const result = await api("/api/node-capability-skills/refresh-assets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    if (status) status.textContent = result.summary || "Visual registry refreshed.";
    resetPages(["nodeCapabilityTimeline", "nodeCapabilityNodes", "nodeCapabilityCaps", "nodeCapabilitySkills", "nodeCapabilityAssets"]);
    await Promise.all([loadNodeCapabilitySkills(), api("/api/stats").then(renderStats), loadArticles()]);
  } catch (error) {
    if (status) status.textContent = error.message;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Refresh Visual Registry";
    }
  }
}

function renderAgentHarnessCard(item, type) {
  const title = item.label || item.agent_id || item.harness_id;
  const kind = item.agent_kind || item.harness_type || type;
  const desc = item.role_summary || item.description || "";
  const skills = (item.skill_refs || []).slice(0, 5);
  const capabilities = (item.capabilities || []).slice(0, 5);
  const configs = (item.config_refs || []).filter((ref) => ref.path).slice(0, 3);
  const surfaces = (item.runtime_surfaces || []).slice(0, 5);
  const masterSkillCount = Number(item.master_skill_count || 0);
  const imageUrl = item.thumbnail_url || item.hero_url || item.image_url;
  const visualStatus = item.visual_generation_status || (imageUrl ? "generated" : "queued");
  return `
    <div class="agent-profile-card${imageUrl ? " has-media" : ""}">
      ${imageUrl ? `
        <div class="agent-profile-media">
          <img src="${nodeCapabilityImage(imageUrl)}" alt="" loading="lazy" />
          <span>${escapeHtml(type === "agent" ? "Agent" : "Harness")}</span>
        </div>
      ` : ""}
      <div class="agent-profile-head">
        <div>
          <strong>${escapeHtml(title)}</strong>
          <p class="muted">${escapeHtml(kind)}${item.primary_harness_label ? ` · ${escapeHtml(item.primary_harness_label)}` : ""}</p>
        </div>
        <span class="chip hot">${escapeHtml(item.status || "active")}</span>
      </div>
      <p>${escapeHtml(shortText(desc, 260))}</p>
      <div class="chips">
        <span class="chip">${compactNumber(item.local_skill_count)} local skills</span>
        <span class="chip">${compactNumber(masterSkillCount)} master skills</span>
        <span class="chip">score ${Number(item.score || 0).toFixed(1)}</span>
        <span class="chip">${escapeHtml(visualStatus)}</span>
      </div>
      <div class="chips">${capabilities.map((cap) => `<span class="chip">${escapeHtml(cap)}</span>`).join("")}</div>
      ${surfaces.length ? `<p class="agent-mini">${surfaces.map(escapeHtml).join(" · ")}</p>` : ""}
      ${skills.length ? `<p class="agent-mini">${skills.map((skill) => escapeHtml(skill.name || skill.label || "")).join(" · ")}</p>` : ""}
      ${configs.length ? `<p class="agent-mini">${configs.map((ref) => escapeHtml(ref.label || ref.path || "")).join(" · ")}</p>` : ""}
    </div>
  `;
}

async function loadAgentsHarnesses() {
  const q = $("#agentHarnessQueryInput")?.value || "";
  const params = new URLSearchParams({ q, limit: "80" });
  const data = await api(`/api/agents?${params.toString()}`);
  const counts = data.counts || {};
  $("#agentHarnessMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.agents)} agents</span>
    <span class="chip">${compactNumber(counts.harnesses)} harnesses</span>
    <span class="chip">${compactNumber(counts.master_skill_links)} skill links</span>
    <span class="chip">${compactNumber(counts.generated_visual_assets)} visuals</span>
    <span class="chip">${compactNumber(counts.links)} links</span>
  `;
  $("#agentHarnessBrief").innerHTML = `<p>${escapeHtml(data.summary || "Agent/harness registry not computed yet.")}</p>`;
  $("#agentProfileGrid").innerHTML = (data.agents || []).map((agent) => renderAgentHarnessCard(agent, "agent")).join("") || `<p class="muted">No agent profiles yet.</p>`;
  $("#harnessProfileGrid").innerHTML = (data.harnesses || []).map((harness) => renderAgentHarnessCard(harness, "harness")).join("") || `<p class="muted">No harness profiles yet.</p>`;
  const skillLinks = (data.links || []).filter((link) => link.target_type === "skill").slice(0, 42);
  renderList("#agentSkillLinkList", "No master skill links yet.", skillLinks.map((link) =>
    row(
      `${link.subject_label} -> ${link.target_label}`,
      `<span class="muted">${escapeHtml(shortText(link.evidence_text || "", 160))}</span>`,
      [link.subject_type, link.relation_type, `score ${Number(link.score || 0).toFixed(1)}`]
    )
  ));
  renderList("#agentRelationList", "No capability relation families yet.", (data.relation_counts || []).map((relation) =>
    row(
      `${relation.relation_type} / ${relation.target_type}`,
      `<span class="muted">avg ${Number(relation.avg_score || 0).toFixed(1)}</span>`,
      [`${compactNumber(relation.n)} links`]
    )
  ));
}

async function loadCapabilityBridges() {
  const q = $("#agentHarnessQueryInput")?.value || "";
  const params = new URLSearchParams({ q, limit: "90" });
  const data = await api(`/api/capability-bridges?${params.toString()}`);
  const counts = data.counts || {};
  $("#capabilityBridgeMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.bridges)} bridges</span>
    <span class="chip">${compactNumber(counts.node_skills)} node capabilities</span>
    <span class="chip">${compactNumber(counts.cards)} cards</span>
    <span class="chip">${compactNumber(counts.turns)} turns</span>
    <span class="chip">${compactNumber(counts.results)} outputs</span>
  `;
  $("#capabilityBridgeGrid").innerHTML = (data.bridges || []).slice(0, 48).map((bridge) => `
    <div class="capability-bridge-card">
      <div class="connection-route">
        <span>${escapeHtml(bridge.agent_label || bridge.harness_label || "Agent")}</span>
        <span>${escapeHtml(bridge.node_skill_label || bridge.node_label || "Hapa capability")}</span>
      </div>
      <p>${escapeHtml(shortText(bridge.explanation || "", 260))}</p>
      <div class="chips">
        <span class="chip hot">${escapeHtml(bridge.relation_type || "bridge")}</span>
        <span class="chip">strength ${Number(bridge.strength_score || 0).toFixed(1)}</span>
        <span class="chip">conf ${Number(bridge.confidence || 0).toFixed(2)}</span>
      </div>
      <p class="agent-mini">${escapeHtml([bridge.skill_label, bridge.card_label, bridge.platform, bridge.result_title].filter(Boolean).slice(0, 4).join(" · "))}</p>
    </div>
  `).join("") || `<p class="muted">No capability bridges yet.</p>`;
  renderList("#capabilityCombinationList", "No bridge combinations yet.", (data.combinations || []).slice(0, 28).map((combo) =>
    row(
      `${combo.agent_label} -> ${combo.node_skill_label}`,
      `<span class="muted">${escapeHtml(combo.skill_label || "")} · ${escapeHtml(combo.node_label || "")}</span><br><span class="muted">${compactNumber(combo.card_count)} cards · ${compactNumber(combo.turn_count)} turns · ${compactNumber(combo.result_count)} outputs</span>`,
      [`strength ${Number(combo.total_strength || 0).toFixed(1)}`, `conf ${Number(combo.avg_confidence || 0).toFixed(2)}`]
    )
  ));
}

function refreshChipList(values, emptyLabel = "none") {
  const list = (values || []).filter(Boolean);
  if (!list.length) return `<span class="chip">${escapeHtml(emptyLabel)}</span>`;
  return list.map((value) => `<span class="chip">${escapeHtml(value)}</span>`).join("");
}

function renderGroupingRefreshDetail(row) {
  if (!row) {
    $("#groupingRefreshDetail").innerHTML = `<p class="muted">Select a grouping surface to inspect provenance and refresh instructions.</p>`;
    return;
  }
  const metadata = row.metadata || {};
  const lastAuto = metadata.last_auto_run || {};
  const dependencies = metadata.dependency_groupings || [];
  const blockers = metadata.auto_blockers || [];
  const watchKeys = metadata.source_watch_keys || [];
  const counts = Object.entries(row.counts || {})
    .filter(([, value]) => value !== null && value !== undefined)
    .map(([key, value]) => `<span class="chip">${escapeHtml(key)} ${compactNumber(value)}</span>`)
    .join("");
  const autoText = row.auto_refreshed ? "Yes" : "No";
  const refreshAction = row.refresh_api || row.refresh_command || row.manual_refresh_explanation || "Inspect the registry row.";
  $("#groupingRefreshDetail").innerHTML = `
    <div class="refresh-detail-head">
      <div>
        <h3>${escapeHtml(row.label || row.grouping_id)}</h3>
        <p class="muted">${escapeHtml(row.description || "")}</p>
      </div>
      <span class="chip hot">${escapeHtml(row.grouping_type || "grouping")}</span>
    </div>
    <div class="refresh-state-grid">
      <div><strong>Last Refreshed</strong><span>${escapeHtml(formatDateTime(row.last_refreshed_at) || "Unknown")}</span></div>
      <div><strong>Auto Refreshed</strong><span>${escapeHtml(autoText)}</span></div>
      <div><strong>Cadence</strong><span>${escapeHtml(row.auto_cadence || "Manual")}</span></div>
      <div><strong>Next Refresh</strong><span>${escapeHtml(formatDateTime(row.next_refresh_at) || "None scheduled")}</span></div>
    </div>
    <div class="refresh-state-grid">
      <div><strong>Runtime</strong><span>${escapeHtml(metadata.expected_runtime_class || "manual")}</span></div>
      <div><strong>Cooldown</strong><span>${compactNumber(metadata.cooldown_seconds || 0)} sec</span></div>
      <div><strong>Last Auto Run</strong><span>${escapeHtml(lastAuto.status || "None")} ${lastAuto.finished_at ? `· ${escapeHtml(formatDateTime(lastAuto.finished_at) || "")}` : ""}</span></div>
      <div><strong>Signature</strong><span>${escapeHtml(shortText(metadata.last_source_signature || "not captured yet", 18))}</span></div>
    </div>
    <p>${escapeHtml(row.source_summary || "")}</p>
    <div class="refresh-field">
      <strong>Auto Plan</strong>
      <div class="chips">
        ${refreshChipList(dependencies.map((item) => `depends ${item}`), "no dependencies")}
        ${refreshChipList(watchKeys.map((item) => `watch ${item}`), "no watch keys")}
        ${refreshChipList(blockers.map((item) => `note ${item}`), "no blockers")}
      </div>
    </div>
    <div class="refresh-field">
      <strong>Source Tables</strong>
      <div class="chips">${refreshChipList(row.source_tables)}</div>
    </div>
    <div class="refresh-field">
      <strong>Source Paths</strong>
      <div class="chips">${refreshChipList(row.source_paths)}</div>
    </div>
    <div class="refresh-field">
      <strong>Source Commands</strong>
      <div class="chips">${refreshChipList(row.source_commands)}</div>
    </div>
    <div class="refresh-field">
      <strong>Output Tables / Views</strong>
      <div class="chips">${refreshChipList([...(row.output_tables || []), ...(row.output_views || [])])}</div>
    </div>
    <div class="refresh-field">
      <strong>Manual Refresh</strong>
      <p class="muted">${escapeHtml(row.manual_refresh_explanation || "No manual refresh note recorded.")}</p>
      <pre>${escapeHtml(refreshAction)}</pre>
    </div>
    <div class="refresh-field">
      <strong>Current Counts</strong>
      <div class="chips">${counts || `<span class="chip">no counts</span>`}</div>
    </div>
    <div class="refresh-field">
      <strong>Run Evidence</strong>
      <p class="muted">${escapeHtml(lastAuto.run_id ? `${lastAuto.run_id} · ${lastAuto.record_count_before || 0} -> ${lastAuto.record_count_after || 0} records${lastAuto.skipped_reason ? ` · skipped: ${lastAuto.skipped_reason}` : ""}${lastAuto.error ? ` · error: ${lastAuto.error}` : ""}` : "No auto run has been recorded yet.")}</p>
    </div>
    <p class="muted">${escapeHtml(row.last_summary || "")}</p>
  `;
}

function renderGroupingRefresh(data) {
  const counts = data.counts || {};
  $("#groupingRefreshMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.groupings)} groupings</span>
    <span class="chip">${compactNumber(counts.auto_refreshed)} auto</span>
    <span class="chip">${compactNumber(counts.manual)} manual</span>
    <span class="chip">as of ${escapeHtml(formatDateTime(data.generated_at) || "now")}</span>
  `;
  const groupings = data.groupings || [];
  if (!state.selectedGroupingRefresh || !groupings.some((row) => row.grouping_id === state.selectedGroupingRefresh)) {
    state.selectedGroupingRefresh = groupings[0]?.grouping_id || "";
  }
  $("#groupingRefreshGrid").innerHTML = groupings.map((row) => {
    const selected = row.grouping_id === state.selectedGroupingRefresh;
    return `
      <button type="button" class="grouping-refresh-card ${selected ? "active" : ""}" data-grouping-id="${escapeHtml(row.grouping_id)}">
        <div class="refresh-card-top">
          <strong>${escapeHtml(row.label || row.grouping_id)}</strong>
          <span class="refresh-pill ${row.auto_refreshed ? "auto" : "manual"}">${row.auto_refreshed ? "auto" : "manual"}</span>
        </div>
        <p>${escapeHtml(shortText(row.source_summary || row.description || "", 190))}</p>
        <div class="chips">
          <span class="chip">${compactNumber(row.record_count)} records</span>
          <span class="chip">last ${escapeHtml(formatDateTime(row.last_refreshed_at) || "unknown")}</span>
          <span class="chip">${escapeHtml(row.grouping_type || "grouping")}</span>
          <span class="chip">${escapeHtml(row.metadata?.expected_runtime_class || "light")}</span>
        </div>
      </button>
    `;
  }).join("") || `<p class="muted">No grouping refresh records yet.</p>`;
  $$(".grouping-refresh-card").forEach((card) => {
    card.addEventListener("click", () => {
      state.selectedGroupingRefresh = card.dataset.groupingId || "";
      renderGroupingRefresh(data);
    });
  });
  renderGroupingRefreshDetail(groupings.find((row) => row.grouping_id === state.selectedGroupingRefresh));
}

async function loadGroupingRefresh(recompute = false) {
  const button = $("#refreshGroupingRegistry");
  if (button && recompute) {
    button.disabled = true;
    button.textContent = "Refreshing...";
  }
  try {
    const data = recompute
      ? await api("/api/grouping-refresh/recompute", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      : await api("/api/grouping-refresh?limit=80");
    renderGroupingRefresh(data);
    return data;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Refresh Registry";
    }
  }
}

async function autoRunGroupingRefresh() {
  const button = $("#autoRunGroupingRefresh");
  const status = $("#groupingRefreshStatus");
  const includeHeavy = Boolean($("#autoRunGroupingHeavy")?.checked);
  if (button) {
    button.disabled = true;
    button.textContent = "Running...";
  }
  if (status) status.textContent = includeHeavy ? "Running eligible auto refreshes, including heavy surfaces..." : "Running eligible auto refreshes...";
  try {
    const result = await api("/api/grouping-refresh/auto-run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ changed_only: true, include_heavy: includeHeavy, reason: "refresh_map_auto_run" }),
    });
    if (status) status.textContent = result.summary || "Auto refresh complete.";
    renderGroupingRefresh(result.grouping_refresh_registry || result);
    return result;
  } catch (error) {
    if (status) status.textContent = error.message;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Run Auto";
    }
  }
}

async function refreshAgentsHarnesses() {
  const status = $("#agentRefreshStatus");
  status.textContent = "Refreshing...";
  try {
    const result = await api("/api/agents/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    status.textContent = result.summary || "Registry refreshed.";
    await loadAgentsHarnesses();
    await loadCapabilityBridges();
    await loadActorDirectory();
    const stats = await api("/api/stats");
    renderStats(stats);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function refreshAgentVisuals() {
  const status = $("#agentRefreshStatus");
  status.textContent = "Refreshing visual slots...";
  try {
    const result = await api("/api/agents/refresh-assets", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    status.textContent = result.summary || "Agent and harness visual registry refreshed.";
    await loadAgentsHarnesses();
    const stats = await api("/api/stats");
    renderStats(stats);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function refreshCapabilityBridges() {
  const status = $("#agentRefreshStatus");
  status.textContent = "Refreshing bridges...";
  try {
    const result = await api("/api/capability-bridges/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    status.textContent = result.summary || "Capability bridges refreshed.";
    await loadCapabilityBridges();
    await loadActorDirectory();
    const stats = await api("/api/stats");
    renderStats(stats);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadSyncStatus(check = false) {
  const data = await api(`/api/sync/status${check ? "?check=1" : ""}`);
  const counts = data.counts || {};
  $("#syncMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.sources)} watched</span>
    <span class="chip">${compactNumber(counts.events)} events</span>
    <span class="chip">${compactNumber(counts.changed_events)} changes</span>
  `;
  renderList("#syncSourceList", "No sync watchers registered yet.", (data.sources || []).map((source) => {
    const info = source.metadata?.signature_info || {};
    return row(
      source.label || source.source_key,
      `<span class="muted">${escapeHtml(source.path || "")}</span><br><span class="muted">last seen ${escapeHtml(source.last_seen_at || "unknown")} · last synced ${escapeHtml(source.last_synced_at || "not yet")} · files ${compactNumber(info.file_count || 0)}</span>`,
      [source.status || "unknown", source.last_event_type || "no event", `${source.poll_seconds || 0}s`]
    );
  }));
}

async function refreshEcosystemSync() {
  const status = $("#agentRefreshStatus");
  status.textContent = "Syncing ecosystem...";
  try {
    const result = await api("/api/sync/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "ui_sync_all", full: false })
    });
    status.textContent = `Synced in ${Number(result.seconds || 0).toFixed(1)}s.`;
    await Promise.all([loadAgentsHarnesses(), loadCapabilityBridges(), loadSyncStatus(), loadEcosystemMap(), loadTopics(), loadArticles()]);
    const stats = await api("/api/stats");
    renderStats(stats);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadTasteProfile() {
  const data = await api("/api/taste-profile?limit=90");
  renderTasteProfile(data);
}

function renderTasteProfile(data) {
  const counts = data.counts || {};
  $("#tasteMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.terms)} terms</span>
    <span class="chip">${compactNumber(counts.evidence)} evidence</span>
    <span class="chip">${compactNumber(counts.music_items)} music items</span>
  `;
  $("#tasteBrief").innerHTML = `<p>${escapeHtml(data.summary || "Taste profile not computed yet.")}</p>`;

  renderList("#tasteAxisList", "No taste axes computed yet.", (data.axes || []).map((axis) =>
    row(
      axis.label,
      escapeHtml(axis.summary || ""),
      [`score ${Number(axis.score || 0).toFixed(1)}`].concat((axis.sources || []).slice(0, 3).map((s) => `${s.source_system}/${s.medium}`))
    )
  ));

  renderList("#tasteTermList", "No taste terms found yet.", (data.top_terms || []).slice(0, 28).map((term) =>
    row(
      term.label,
      `<span class="muted">${compactNumber(term.item_count)} items · ${compactNumber(term.evidence_count)} evidence records · ${compactNumber(term.source_count)} source systems</span>`,
      [term.term_type, `score ${Number(term.score || 0).toFixed(1)}`].concat((term.media_mix || []).slice(0, 2).map((s) => `${s.source_system}/${s.medium}`))
    )
  ));

  const musicTypes = new Set(["genre", "vibe", "sound", "track_reference", "production"]);
  const musicTerms = Object.entries(data.terms_by_type || {})
    .filter(([type]) => musicTypes.has(type))
    .flatMap(([, terms]) => terms)
    .sort((a, b) => (b.score || 0) - (a.score || 0))
    .slice(0, 24);
  renderList("#musicSignalList", "No music signals found yet.", musicTerms.map((term) =>
    row(
      term.label,
      `<span class="muted">${escapeHtml(term.term_type)} · ${compactNumber(term.item_count)} items</span>`,
      [`score ${Number(term.score || 0).toFixed(1)}`].concat((term.media_mix || []).slice(0, 2).map((s) => `${s.source_system}/${s.medium}`))
    )
  ));

  renderList("#mediaSignalList", "No media signals found yet.", (data.source_mix || []).slice(0, 24).map((signal) =>
    row(
      `${signal.source_system} / ${signal.medium}`,
      `<span class="muted">${escapeHtml(signal.signal_type)} · ${compactNumber(signal.evidence_count)} evidence rows</span>`,
      [`weight ${Number(signal.weight || 0).toFixed(1)}`]
    )
  ));

  renderList("#musicItemList", "No imported music items yet.", (data.music_items || []).slice(0, 28).map((item) =>
    row(
      item.title,
      escapeHtml(shortText(item.description || item.creator_display || item.source_system, 180)),
      [item.source_system, item.medium, item.kind],
      () => inspectItem(item.item_id)
    )
  ));

  renderList("#tasteBridgeList", "No cross-media bridges found yet.", (data.cross_media_bridges || []).map((bridge) =>
    row(
      bridge.label,
      (bridge.media_mix || []).slice(0, 5).map((s) => `${escapeHtml(s.source_system)}/${escapeHtml(s.medium)} ${Number(s.weight || 0).toFixed(1)}`).join(" · "),
      [bridge.term_type, `${compactNumber(bridge.source_count)} sources`, `score ${Number(bridge.score || 0).toFixed(1)}`]
    )
  ));
}

async function loadAttributionProfile() {
  const data = await api("/api/attribution/profile?limit=80");
  renderAttributionProfile(data);
}

function renderAttributionProfile(data) {
  const counts = data.counts || {};
  $("#attributionMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.actors)} actors</span>
    <span class="chip">${compactNumber(counts.attributions)} links</span>
    <span class="chip">${compactNumber(counts.memory_states)} memory states</span>
  `;
  $("#attributionBrief").innerHTML = `<p>${escapeHtml(data.summary || "Attribution layer not computed yet.")}</p>`;

  renderList("#actorList", "No actors registered yet.", (data.actors || []).slice(0, 40).map((actor) =>
    row(
      actor.display_name,
      `<span class="muted">${escapeHtml(actor.actor_type)} · ${compactNumber(actor.created_count)} created · ${compactNumber(actor.consumed_count)} consumed · ${compactNumber(actor.active_memory_count)} active memory</span>`,
      [`${compactNumber(actor.attribution_count)} links`, `${compactNumber(actor.memory_count)} memory`]
    )
  ));

  renderList("#avatarList", "No avatar profiles registered yet.", (data.avatar_profiles || []).map((avatar) =>
    row(
      avatar.name,
      `<span class="muted">${escapeHtml(avatar.avatar_type)} · owner ${escapeHtml(avatar.owner_name || "")} · base ${escapeHtml(avatar.base_actor_name || "")}</span><br>${escapeHtml(shortText((avatar.priorities || []).join("; "), 170))}`,
      [avatar.status, `${compactNumber(avatar.active_memory_records)} memory`].concat((avatar.skill_focus || []).slice(0, 2))
    )
  ));

  renderList("#creatorConsumerList", "No attribution matrix yet.", (data.creator_consumer_matrix || []).slice(0, 36).map((entry) =>
    row(
      `${entry.role} · ${entry.actor_type}`,
      `<span class="muted">${escapeHtml(entry.target_type)} targets</span>`,
      [`${compactNumber(entry.n)} links`]
    )
  ));

  renderList("#memoryStateList", "No memory states registered yet.", (data.memory_states || []).slice(0, 36).map((memory) =>
    row(
      `${memory.display_name} · ${memory.memory_state}`,
      `<span class="muted">${escapeHtml(memory.actor_type)} · ${escapeHtml(memory.residency)} · ${escapeHtml(memory.consumed_via || "")}${memory.latest ? ` · latest ${escapeHtml(memory.latest)}` : ""}</span>`,
      [`${compactNumber(memory.n)} records`]
    )
  ));
}

function actorDirectoryImageUrl(actor) {
  const media = actor.media_assets || [];
  const preferred = media.find((asset) => ["logo", "headshot", "avatar"].includes(asset.asset_type)) || media[0];
  return actor.logo_url || actor.headshot_url || preferred?.thumbnail_url || preferred?.source_url || "";
}

function actorDirectorySummary(actor) {
  return actor.bio
    || actor.public_contact_summary
    || actor.agent_role_summary
    || actor.description
    || actor.recent_attributions?.[0]?.target_title
    || "No actor summary fetched yet.";
}

function actorDirectoryRow(actor) {
  const img = actorDirectoryImageUrl(actor);
  const capabilities = (actor.agent_capabilities || []).slice(0, 3);
  const aliases = (actor.aliases || []).filter((alias) => alias && alias !== actor.display_name).slice(0, 3);
  const desc = `
    <div class="actor-directory-row">
      ${img ? `<img class="creator-thumb" src="${escapeHtml(img)}" alt="${escapeHtml(actor.display_name)}" loading="lazy" />` : `<div class="creator-thumb placeholder">${escapeHtml((actor.display_name || "?").slice(0, 1).toUpperCase())}</div>`}
      <div>
        <span class="muted">${escapeHtml(shortText(actorDirectorySummary(actor), 210))}</span>
        <div class="creator-mini">${escapeHtml([...(actor.source_systems || []).slice(0, 3), ...capabilities, ...aliases].slice(0, 5).join(" · ") || "actor registry")}</div>
      </div>
    </div>
  `;
  const chips = [
    actor.directory_group || actor.actor_type,
    actor.creator_type || actor.agent_kind || actor.actor_type,
    `${compactNumber(actor.attribution_count)} links`,
    `${compactNumber(actor.created_count)} created`,
  ];
  if (actor.creator_item_count) chips.push(`${compactNumber(actor.creator_item_count)} items`);
  if (actor.agent_master_skill_count) chips.push(`${compactNumber(actor.agent_master_skill_count)} master skills`);
  return row(actor.display_name, desc, chips.filter(Boolean), () => inspectActorDirectory(actor));
}

async function loadActorDirectory() {
  state.actorDirectoryGroup = $("#actorDirectoryGroupFilter")?.value || "";
  state.actorDirectoryRole = $("#actorDirectoryRoleFilter")?.value || "";
  state.actorDirectorySource = $("#actorDirectorySourceFilter")?.value || "";
  state.actorDirectoryQuery = $("#actorDirectoryQueryInput")?.value || "";
  const params = new URLSearchParams({
    q: state.actorDirectoryQuery,
    group: state.actorDirectoryGroup,
    role: state.actorDirectoryRole,
    source_system: state.actorDirectorySource,
    limit: "180",
  });
  const data = await api(`/api/actors?${params.toString()}`);
  renderActorDirectory(data);
}

function renderActorDirectory(data) {
  const counts = data.counts || {};
  $("#actorDirectoryMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.actors)} actors</span>
    <span class="chip">${compactNumber(counts.creator_profiles)} creators</span>
    <span class="chip">${compactNumber(counts.author_actors)} authors</span>
    <span class="chip">${compactNumber(counts.agent_profiles)} agents</span>
    <span class="chip">${compactNumber(counts.maintainers)} maintainers</span>
  `;
  $("#actorDirectoryBrief").innerHTML = `<p>${escapeHtml(data.summary || "Actor directory has not been indexed yet.")}</p>`;
  renderPagedList(
    "#actorDirectoryList",
    "No actors match the current filters.",
    (data.actors || []).map(actorDirectoryRow),
    "actorDirectory",
    PAGE_SIZE.actorDirectory
  );
  renderList("#actorDirectoryGroupList", "No actor groups yet.", (data.group_mix || []).map((entry) =>
    row(
      entry.directory_group || "other",
      `<span class="muted">${compactNumber(entry.created)} created links · ${compactNumber(entry.linked_items)} linked items</span>`,
      [`${compactNumber(entry.n)} actors`, `${compactNumber(entry.attributions)} links`]
    )
  ));
  renderList("#actorDirectoryTypeList", "No actor types yet.", (data.type_mix || []).map((entry) =>
    row(
      entry.actor_type || "unknown",
      `<span class="muted">${compactNumber(entry.created)} created · ${compactNumber(entry.consumed)} consumed</span>`,
      [`${compactNumber(entry.n)} actors`, `${compactNumber(entry.attributions)} links`]
    )
  ));
  renderList("#actorDirectoryRoleList", "No attribution roles yet.", (data.role_mix || []).map((entry) =>
    row(entry.role || "unknown", `<span class="muted">${compactNumber(entry.actors)} actors</span>`, [`${compactNumber(entry.n)} links`])
  ));
  renderList("#actorDirectorySourceList", "No source mix yet.", (data.source_mix || []).map((entry) =>
    row(entry.source_system || "unknown", `<span class="muted">${compactNumber(entry.actors)} actors</span>`, [`${compactNumber(entry.n)} links`])
  ));
  if ((data.actors || []).length && !state.selectedActor) {
    inspectActorDirectory(data.actors[0], false);
  }
}

function attributionTargetLabel(entry) {
  return entry.target_title || entry.target_id || "target";
}

function inspectActorDirectory(actor, switchView = true) {
  state.selectedActor = actor;
  const img = actorDirectoryImageUrl(actor);
  const contacts = actor.contacts || [];
  const media = actor.media_assets || [];
  const attributions = actor.recent_attributions || [];
  const memories = actor.memory_states || [];
  const agentLinks = actor.agent_links || [];
  const sourceSystems = actor.source_systems || [];
  const aliases = actor.aliases || [];
  const capabilities = actor.agent_capabilities || [];
  const skillRefs = actor.agent_skill_refs || [];
  const configRefs = actor.agent_config_refs || [];
  $("#actorDirectoryInspector").innerHTML = `
    <p class="panel-title">Actor Inspector</p>
    <div class="creator-head">
      ${img ? `<img class="creator-hero-thumb" src="${escapeHtml(img)}" alt="${escapeHtml(actor.display_name)}" loading="lazy" />` : `<div class="creator-hero-thumb placeholder">${escapeHtml((actor.display_name || "?").slice(0, 1).toUpperCase())}</div>`}
      <div>
        <h2>${escapeHtml(actor.display_name)}</h2>
        <p class="muted">${escapeHtml(actor.directory_group || "actor")} · ${escapeHtml(actor.actor_type || "")}${actor.creator_type ? ` · ${escapeHtml(actor.creator_type)}` : ""}${actor.agent_kind ? ` · ${escapeHtml(actor.agent_kind)}` : ""}</p>
      </div>
    </div>
    <div class="rank-line">
      <span class="chip hot">${compactNumber(actor.attribution_count)} attribution links</span>
      <span class="chip">${compactNumber(actor.created_count)} created</span>
      <span class="chip">${compactNumber(actor.consumed_count)} consumed</span>
      <span class="chip">${compactNumber(actor.memory_count)} memory</span>
      ${actor.creator_item_count ? `<span class="chip">${compactNumber(actor.creator_item_count)} items</span>` : ""}
      ${actor.agent_master_skill_count ? `<span class="chip">${compactNumber(actor.agent_master_skill_count)} master skills</span>` : ""}
    </div>
    <h3>Profile</h3>
    <p class="row-desc evidence">${escapeHtml(actorDirectorySummary(actor))}</p>
    <div class="chips">
      ${(actor.profile_kinds || []).map((kind) => `<span class="chip">${escapeHtml(kind)}</span>`).join("")}
      ${sourceSystems.slice(0, 5).map((source) => `<span class="chip">${escapeHtml(source)}</span>`).join("")}
      ${actor.primary_harness_label ? `<span class="chip">${escapeHtml(actor.primary_harness_label)}</span>` : ""}
      ${actor.agent_model_profile ? `<span class="chip">${escapeHtml(actor.agent_model_profile)}</span>` : ""}
    </div>
    <h3>Aliases + Sources</h3>
    <p class="row-desc">${escapeHtml(aliases.slice(0, 12).join(" · ") || "No aliases registered yet.")}</p>
    <div class="link-row">
      ${actor.canonical_url ? `<a href="${escapeHtml(actor.canonical_url)}" target="_blank" rel="noreferrer">Canonical</a>` : ""}
      ${actor.official_site_url ? `<a href="${escapeHtml(actor.official_site_url)}" target="_blank" rel="noreferrer">Official site</a>` : ""}
      ${actor.bio_source_url ? `<a href="${escapeHtml(actor.bio_source_url)}" target="_blank" rel="noreferrer">Bio source</a>` : ""}
    </div>
    <h3>Contacts</h3>
    <div class="contact-grid">
      ${contacts.map((contact) => `
        <a class="contact-pill" href="${escapeHtml(contactLink(contact))}" target="_blank" rel="noreferrer">
          <strong>${escapeHtml(contact.label || contact.contact_type)}</strong>
          <span>${escapeHtml(shortText(contact.value, 70))}</span>
          <em>${escapeHtml(contact.review_status)} · ${Number(contact.confidence || 0).toFixed(2)}</em>
        </a>
      `).join("") || "<p class=\"muted\">No contact records on this actor.</p>"}
    </div>
    <h3>Recent Created / Consumed Links</h3>
    <div class="actor-mini-list">
      ${attributions.map((entry) => `
        <div class="actor-mini-row">
          <strong>${escapeHtml(attributionTargetLabel(entry))}</strong>
          <span>${escapeHtml(entry.role || "")} · ${escapeHtml(entry.source_system || entry.item_source_system || "")} · ${escapeHtml(entry.target_type || "")}</span>
          ${entry.attribution_display ? `<p class="muted">${escapeHtml(entry.attribution_display)}</p>` : ""}
        </div>
      `).join("") || "<p class=\"muted\">No attribution links found.</p>"}
    </div>
    <h3>Agent Skills / Capability Links</h3>
    <div class="chips">${capabilities.slice(0, 10).map((cap) => `<span class="chip">${escapeHtml(cap)}</span>`).join("")}</div>
    <div class="actor-mini-list">
      ${agentLinks.map((link) => `
        <div class="actor-mini-row">
          <strong>${escapeHtml(link.target_label || link.target_type)}</strong>
          <span>${escapeHtml(link.relation_type || "")} · score ${Number(link.score || 0).toFixed(1)} · ${compactNumber(link.evidence_count)} evidence</span>
        </div>
      `).join("") || "<p class=\"muted\">No agent capability links on this actor.</p>"}
    </div>
    ${(skillRefs.length || configRefs.length) ? `
      <h3>Skill + Config Refs</h3>
      <p class="row-desc">${escapeHtml(skillRefs.slice(0, 8).map((skill) => skill.name || skill.label || "").filter(Boolean).join(" · "))}</p>
      <p class="row-desc">${escapeHtml(configRefs.slice(0, 6).map((ref) => ref.label || ref.path || "").filter(Boolean).join(" · "))}</p>
    ` : ""}
    <h3>Memory States</h3>
    <div class="actor-mini-list">
      ${memories.map((memory) => `
        <div class="actor-mini-row">
          <strong>${escapeHtml(memory.target_title || memory.target_id)}</strong>
          <span>${escapeHtml(memory.memory_state || "")} · ${escapeHtml(memory.residency || "")} · ${escapeHtml(memory.consumed_via || "")}</span>
        </div>
      `).join("") || "<p class=\"muted\">No memory state records found.</p>"}
    </div>
    ${media.length ? `
      <h3>Media</h3>
      <div class="asset-grid">
        ${media.map((asset) => `
          <a class="asset-card" href="${escapeHtml(asset.source_url)}" target="_blank" rel="noreferrer">
            <img class="asset-thumb" src="${escapeHtml(asset.thumbnail_url || asset.source_url)}" alt="${escapeHtml(asset.asset_type)}" loading="lazy" />
            <span class="asset-name">${escapeHtml(asset.asset_type)}</span>
          </a>
        `).join("")}
      </div>
    ` : ""}
  `;
  if (switchView) activate("actors");
}

function creatorImageUrl(creator) {
  const media = creator.media_assets || [];
  const preferred = media.find((asset) => asset.asset_type === "logo" || asset.asset_type === "headshot" || asset.asset_type === "avatar") || media[0];
  return creator.logo_url || creator.headshot_url || preferred?.thumbnail_url || preferred?.source_url || "";
}

function creatorRow(creator) {
  const img = creatorImageUrl(creator);
  const contactTypes = (creator.contact_types || []).slice(0, 4);
  const desc = `
    <div class="creator-row">
      ${img ? `<img class="creator-thumb" src="${escapeHtml(img)}" alt="${escapeHtml(creator.display_name)}" loading="lazy" />` : `<div class="creator-thumb placeholder">${escapeHtml((creator.display_name || "?").slice(0, 1).toUpperCase())}</div>`}
      <div>
        <span class="muted">${escapeHtml(shortText(creator.bio || creator.public_contact_summary || creator.canonical_url || "No public bio fetched yet.", 190))}</span>
        <div class="creator-mini">${escapeHtml(contactTypes.join(" · ") || "queued for public enrichment")}</div>
      </div>
    </div>
  `;
  return row(
    creator.display_name,
    desc,
    [
      creator.creator_type,
      creator.primary_source_system || "source unknown",
      `${compactNumber(creator.item_count)} items`,
      `${compactNumber(creator.contact_count)} contacts`,
      creator.crm_status,
    ],
    () => inspectCreator(creator)
  );
}

async function loadCreators() {
  state.creatorType = $("#creatorTypeFilter")?.value || "";
  state.creatorSource = $("#creatorSourceFilter")?.value || "";
  state.creatorQuery = $("#creatorQueryInput")?.value || "";
  const params = new URLSearchParams({
    q: state.creatorQuery,
    creator_type: state.creatorType,
    source_system: state.creatorSource,
    contact_type: state.creatorContactType,
    limit: "100",
  });
  const data = await api(`/api/creators?${params.toString()}`);
  renderCreators(data);
}

function renderCreators(data) {
  const counts = data.counts || {};
  $("#creatorMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.creators)} creators</span>
    <span class="chip">${compactNumber(counts.contacts)} contacts</span>
    <span class="chip">${compactNumber(counts.media_assets)} images</span>
    <span class="chip">${compactNumber(counts.queued_jobs)} queued</span>
  `;
  $("#creatorBrief").innerHTML = `
    <p>${escapeHtml(data.summary || "Creator CRM has not been seeded yet.")}</p>
    <p class="muted">${escapeHtml((data.policy?.allowed || []).slice(0, 3).join(" · "))}</p>
  `;
  renderPagedList("#creatorList", "No creators match the current filters.", (data.creators || []).map(creatorRow), "creators", PAGE_SIZE.creators);
  renderList("#creatorTypeList", "No creator type mix yet.", (data.type_mix || []).map((entry) =>
    row(entry.creator_type || "unknown", `<span class="muted">${compactNumber(entry.items)} linked items</span>`, [`${compactNumber(entry.n)} creators`])
  ));
  renderList("#creatorSourceList", "No creator source mix yet.", (data.source_mix || []).map((entry) =>
    row(entry.source_system || "unknown", `<span class="muted">${compactNumber(entry.items)} linked items</span>`, [`${compactNumber(entry.n)} creators`])
  ));
  renderList("#creatorContactList", "No public contact channels yet.", (data.contact_mix || []).map((entry) =>
    row(entry.contact_type, `<span class="muted">${compactNumber(entry.creators)} creators</span>`, [`${compactNumber(entry.n)} records`])
  ));
  renderList("#creatorJobList", "No creator enrichment jobs queued.", (data.job_mix || []).map((entry) =>
    row(`${entry.status} · ${entry.job_type}`, `<span class="muted">priority ${escapeHtml(entry.priority || "")}</span>`, [`${compactNumber(entry.n)} jobs`])
  ));
  if ((data.creators || []).length && !state.selectedCreator) {
    inspectCreator(data.creators[0], false);
  }
}

function contactLink(contact) {
  if (contact.contact_type === "email") return `mailto:${contact.value}`;
  return contact.url || contact.value || "#";
}

function inspectCreator(creator, switchView = true) {
  state.selectedCreator = creator;
  const img = creatorImageUrl(creator);
  const contacts = creator.contacts || [];
  const jobs = creator.jobs || [];
  const media = creator.media_assets || [];
  $("#creatorInspector").innerHTML = `
    <p class="panel-title">Creator Inspector</p>
    <div class="creator-head">
      ${img ? `<img class="creator-hero-thumb" src="${escapeHtml(img)}" alt="${escapeHtml(creator.display_name)}" loading="lazy" />` : `<div class="creator-hero-thumb placeholder">${escapeHtml((creator.display_name || "?").slice(0, 1).toUpperCase())}</div>`}
      <div>
        <h2>${escapeHtml(creator.display_name)}</h2>
        <p class="muted">${escapeHtml(creator.creator_type)} · ${escapeHtml(creator.primary_source_system || "")} · ${compactNumber(creator.item_count)} linked items · ${compactNumber(creator.exposure_count)} exposures</p>
      </div>
    </div>
    <div class="rank-line">
      <span class="chip hot">${escapeHtml(creator.crm_status)}</span>
      <span class="chip">${compactNumber(creator.contact_count)} contacts</span>
      <span class="chip">${compactNumber(creator.media_asset_count)} media</span>
      <span class="chip">${compactNumber(creator.queued_job_count)} queued jobs</span>
    </div>
    <h3>Public Bio</h3>
    <p class="row-desc evidence">${escapeHtml(creator.bio || "No public bio fetched yet.")}</p>
    ${creator.bio_source_url ? `<p class="row-desc"><a href="${escapeHtml(creator.bio_source_url)}" target="_blank" rel="noreferrer">Bio source</a></p>` : ""}
    <h3>Public Contacts + Aliases</h3>
    <div class="contact-grid">
      ${contacts.map((contact) => `
        <a class="contact-pill" href="${escapeHtml(contactLink(contact))}" target="_blank" rel="noreferrer">
          <strong>${escapeHtml(contact.label || contact.contact_type)}</strong>
          <span>${escapeHtml(shortText(contact.value, 70))}</span>
          <em>${escapeHtml(contact.review_status)} · ${Number(contact.confidence || 0).toFixed(2)}</em>
        </a>
      `).join("") || "<p class=\"muted\">No public contacts found yet.</p>"}
    </div>
    <h3>Headshots / Logos</h3>
    <div class="asset-grid">
      ${media.map((asset) => `
        <a class="asset-card" href="${escapeHtml(asset.source_url)}" target="_blank" rel="noreferrer">
          <img class="asset-thumb" src="${escapeHtml(asset.thumbnail_url || asset.source_url)}" alt="${escapeHtml(asset.asset_type)}" loading="lazy" />
          <span class="asset-name">${escapeHtml(asset.asset_type)}</span>
          <span class="asset-meta">${escapeHtml(asset.review_status)} · ${Number(asset.confidence || 0).toFixed(2)}</span>
        </a>
      `).join("") || "<p class=\"muted\">No image/logo assets fetched yet.</p>"}
    </div>
    <h3>Source URLs</h3>
    <div class="link-row">
      ${creator.canonical_url ? `<a href="${escapeHtml(creator.canonical_url)}" target="_blank" rel="noreferrer">Canonical</a>` : ""}
      ${creator.official_site_url ? `<a href="${escapeHtml(creator.official_site_url)}" target="_blank" rel="noreferrer">Official site</a>` : ""}
      ${creator.image_source_url ? `<a href="${escapeHtml(creator.image_source_url)}" target="_blank" rel="noreferrer">Image source</a>` : ""}
    </div>
    <h3>Enrichment Queue</h3>
    ${jobs.map((job) => `<p class="row-desc">${escapeHtml(job.status)} · ${escapeHtml(job.job_type)} · priority ${escapeHtml(job.priority)} · attempts ${escapeHtml(job.attempts)}</p>`).join("") || "<p class=\"muted\">No jobs registered.</p>"}
    <h3>Policy Boundary</h3>
    <p class="row-desc evidence">${escapeHtml((creator.contact_policy?.disallowed || []).join("; "))}</p>
  `;
  if (switchView) activate("creators");
}

async function loadTimeline() {
  state.timelineEventType = $("#timelineEventFilter")?.value || "";
  state.timelineLayer = $("#timelineLayerFilter")?.value || "";
  state.timelineVector = $("#timelineVectorFilter")?.value || "";
  state.timelineScale = $("#timelineScaleFilter")?.value || "month";
  state.timelineSource = $("#timelineSourceFilter")?.value || "";
  state.timelineQuery = $("#timelineQueryInput")?.value || "";
  const params = new URLSearchParams({
    event_type: state.timelineEventType,
    layer: state.timelineLayer,
    vector: state.timelineVector,
    scale: state.timelineScale,
    source_system: state.timelineSource,
    q: state.timelineQuery,
    limit: "240",
  });
  const data = await api(`/api/timeline?${params.toString()}`);
  renderTimeline(data);
}

function timelineTone(eventType) {
  if (eventType === "content_created") return "created";
  if (eventType === "content_purchased") return "purchased";
  if (eventType === "hapa_node_created") return "node";
  if (eventType === "node_capability_added") return "capability";
  if (eventType === "ai_turn_prompted" || eventType === "ai_turn_responded") return "turn";
  return "viewed";
}

function timelineLayerLabel(layer) {
  return {
    hapa_turn: "Hapa turns",
    hapa_node: "Hapa nodes",
    node_capability: "Node capabilities",
    content_consumed: "Content consumed",
  }[layer] || layer || "Timeline";
}

function timelineLayerTone(layer) {
  return {
    hapa_turn: "turn",
    hapa_node: "node",
    node_capability: "capability",
    content_consumed: "viewed",
  }[layer] || "created";
}

function timelineEventRow(event) {
  const el = document.createElement("div");
  const targetType = event.target_type || "item";
  const targetId = event.target_id || event.item_id || "";
  const itemId = event.item_id || "";
  el.className = `timeline-event ${timelineTone(event.event_type)}`;
  el.setAttribute("role", "button");
  el.tabIndex = 0;
  el.dataset.targetType = targetType;
  el.dataset.targetId = targetId;
  el.dataset.itemId = itemId;
  el.innerHTML = `
    <div class="timeline-date">${escapeHtml(formatDate(event.event_at))}</div>
    <div class="timeline-body">
      <div class="row-title">${escapeHtml(event.title || targetId || itemId || "Untitled")}</div>
      <div class="row-desc">
        ${escapeHtml(event.actor_alias || event.actor_name || "unknown actor")} · ${escapeHtml(event.event_type || "")}
        ${event.related_actor_alias ? ` · related ${escapeHtml(event.related_actor_alias)}` : ""}
      </div>
      <div class="chips">
        <span class="chip">${escapeHtml(event.event_action || "")}</span>
        <span class="chip">${escapeHtml(event.source_system || "")}</span>
        <span class="chip">${escapeHtml(event.date_precision || "")}</span>
        <span class="chip">conf ${Number(event.confidence || 0).toFixed(2)}</span>
      </div>
    </div>
  `;
  const openTarget = () => {
    if (!targetId && !itemId) return;
    if (targetType === "ai_turn") inspectTurn(targetId);
    else inspectItem(itemId || targetId);
  };
  el.addEventListener("click", openTarget);
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter") openTarget();
  });
  return el;
}

function timelineMetricRow(event) {
  const el = document.createElement("div");
  const targetType = event.target_type || event.metric_subject_type || "item";
  const targetId = event.target_id || event.metric_subject_id || "";
  const itemId = event.item_id || "";
  el.className = `timeline-metric-row ${timelineLayerTone(event.activity_layer)}`;
  el.setAttribute("role", "button");
  el.tabIndex = 0;
  el.innerHTML = `
    <span>${escapeHtml(formatDate(event.event_at))}</span>
    <strong>${escapeHtml(timelineLayerLabel(event.activity_layer))}</strong>
    <span>${escapeHtml((event.activity_vector || "").replaceAll("_", " "))}</span>
    <span>${escapeHtml(shortText(event.metric_subject_label || event.title || targetId || itemId, 84))}</span>
    <span>${compactNumber(event.input_words)}</span>
    <span>${compactNumber(event.output_words)}</span>
    <span>${compactNumber(event.content_words)} / ${compactHours(event.content_hours)}</span>
    <span>${compactNumber(event.code_lines)}</span>
    <span>${compactNumber(event.capability_count)}</span>
  `;
  const openTarget = () => {
    if (targetType === "ai_turn" && targetId) inspectTurn(targetId);
    else if (itemId || targetId) inspectItem(itemId || targetId);
  };
  el.addEventListener("click", openTarget);
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter") openTarget();
  });
  return el;
}

function renderTimelineVectorOptions(activity) {
  const select = $("#timelineVectorFilter");
  if (!select) return;
  const current = state.timelineVector;
  const vectors = (activity.available_vectors || [])
    .filter((entry) => !state.timelineLayer || entry.activity_layer === state.timelineLayer)
    .slice(0, 80);
  select.innerHTML = `<option value="">All vectors</option>${vectors.map((entry) => `
    <option value="${escapeHtml(entry.activity_vector)}">${escapeHtml(timelineLayerLabel(entry.activity_layer))} · ${escapeHtml(String(entry.activity_vector || "").replaceAll("_", " "))} (${compactNumber(entry.n)})</option>
  `).join("")}`;
  select.value = vectors.some((entry) => entry.activity_vector === current) ? current : "";
  state.timelineVector = select.value;
}

function renderTimelineDashboard(activity) {
  const totals = activity.totals || {};
  const layers = activity.by_layer || [];
  const daily = activity.daily?.summary || {};
  $("#timelineDashboard").innerHTML = `
    <div class="metric-strip">
      <div class="metric-tile"><span>Daily active</span><strong>${compactNumber(daily.active_days || 0)}</strong></div>
      <div class="metric-tile"><span>Peak day</span><strong>${escapeHtml(daily.peak_day || "n/a")}</strong></div>
      <div class="metric-tile"><span>Prompt words</span><strong>${compactNumber(totals.input_words)}</strong></div>
      <div class="metric-tile"><span>Model words</span><strong>${compactNumber(totals.output_words)}</strong></div>
      <div class="metric-tile"><span>Consumed</span><strong>${compactHours(totals.content_hours)}</strong></div>
      <div class="metric-tile"><span>Content words</span><strong>${compactNumber(totals.content_words)}</strong></div>
      <div class="metric-tile"><span>Node code</span><strong>${compactNumber(totals.code_lines)}</strong></div>
      <div class="metric-tile"><span>Capabilities</span><strong>${compactNumber(totals.capability_count)}</strong></div>
    </div>
    <div class="timeline-layer-grid">
      ${layers.map((entry) => `
        <div class="timeline-layer ${timelineLayerTone(entry.activity_layer)}">
          <strong>${escapeHtml(timelineLayerLabel(entry.activity_layer))}</strong>
          <span>${compactNumber(entry.events)} events · ${compactNumber((entry.input_words || 0) + (entry.output_words || 0) + (entry.content_words || 0))} words</span>
          <em>${compactHours(entry.content_hours)} · ${compactNumber(entry.code_lines)} loc · ${compactNumber(entry.capability_count)} caps</em>
        </div>
      `).join("") || "<p class=\"muted\">No metric layers match this filter.</p>"}
    </div>
  `;
}

function renderTimelineSeries(activity) {
  const rows = activity.series || [];
  const bucketMap = new Map();
  rows.forEach((entry) => {
    if (!entry.bucket) return;
    const bucket = bucketMap.get(entry.bucket) || { bucket: entry.bucket, layers: [], totalEvents: 0, words: 0, hours: 0, code: 0, caps: 0 };
    bucket.layers.push(entry);
    bucket.totalEvents += Number(entry.events || 0);
    bucket.words += Number(entry.input_words || 0) + Number(entry.output_words || 0) + Number(entry.content_words || 0);
    bucket.hours += Number(entry.content_hours || 0);
    bucket.code += Number(entry.code_lines || 0);
    bucket.caps += Number(entry.capability_count || 0);
    bucketMap.set(entry.bucket, bucket);
  });
  const buckets = [...bucketMap.values()].slice(-120);
  const maxEvents = Math.max(1, ...buckets.map((bucket) => bucket.totalEvents));
  $("#timelineSeries").innerHTML = buckets.map((bucket) => `
    <div class="timeline-series-row">
      <span class="timeline-series-bucket">${escapeHtml(bucket.bucket)}</span>
      <div class="timeline-series-bars" title="${escapeHtml(`${bucket.totalEvents} events`)}">
        ${bucket.layers.map((layer) => {
          const width = Math.max(3, (Number(layer.events || 0) / maxEvents) * 100);
          return `<span class="timeline-bar ${timelineLayerTone(layer.activity_layer)}" style="width:${width}%"><em>${escapeHtml(timelineLayerLabel(layer.activity_layer))}</em></span>`;
        }).join("")}
      </div>
      <span class="timeline-series-values">${compactNumber(bucket.totalEvents)} ev · ${compactNumber(bucket.words)} words · ${compactHours(bucket.hours)} · ${compactNumber(bucket.code)} loc · ${compactNumber(bucket.caps)} caps</span>
    </div>
  `).join("") || "<p class=\"muted\">No timeline series for this filter.</p>";
}

function renderTimelineMetricTable(activity) {
  const rows = (activity.events || []).map(timelineMetricRow);
  const target = $("#timelineMetricTable");
  target.innerHTML = `
    <div class="timeline-metric-header">
      <span>Date</span><span>Layer</span><span>Vector</span><span>Subject</span><span>In</span><span>Out</span><span>Consumed</span><span>LOC</span><span>Caps</span>
    </div>
    <div id="timelineMetricRows"></div>
  `;
  renderPagedList("#timelineMetricRows", "No metric events match this filter.", rows, "timelineMetrics", PAGE_SIZE.timelineMetrics);
}

function renderTimeline(data) {
  const counts = data.counts || {};
  const activity = data.activity || {};
  const daily = activity.daily?.summary || {};
  renderTimelineVectorOptions(activity);
  $("#timelineMeta").innerHTML = `
    <span class="chip hot">${escapeHtml(activity.scale || state.timelineScale || "month")} scale</span>
    <span class="chip hot">${compactNumber(counts.timeline_events)} events</span>
    <span class="chip hot">${compactNumber(counts.timeline_activity_metrics)} metrics</span>
    <span class="chip">${compactNumber(daily.active_days || 0)} active days</span>
    <span class="chip">latest ${escapeHtml(daily.latest_day || "n/a")}</span>
    <span class="chip">${compactNumber(counts.content_created)} created</span>
    <span class="chip">${compactNumber(counts.content_viewed)} viewed</span>
    <span class="chip">${compactNumber(counts.content_purchased)} purchased</span>
    <span class="chip">${compactNumber((counts.ai_turn_prompted || 0) + (counts.ai_turn_responded || 0))} AI turn events</span>
    <span class="chip">${compactNumber(counts.hapa_node_created)} nodes</span>
    <span class="chip">${compactNumber(counts.node_capability_added)} caps</span>
  `;
  $("#timelineBrief").innerHTML = `<p>${escapeHtml(data.summary || "Timeline layer not computed yet.")}</p>
    <p class="muted">Daily view uses <code>time_bucket_day</code> to inspect the exact days where knowledge intake, AI turns, Hapa node work, and capability changes landed. Refresh the timeline metrics after new imports or node/skill updates.</p>`;
  renderTimelineDashboard(activity);
  renderTimelineSeries(activity);
  renderTimelineMetricTable(activity);

  renderPagedList("#timelineEventList", "No timeline events match this filter.", (data.events || []).map(timelineEventRow), "timeline", PAGE_SIZE.timeline);

  renderList("#timelineCoverageList", "No coverage yet.", (data.coverage || []).map((entry) =>
    row(
      entry.source_system,
      `<span class="muted">${compactNumber(entry.items)} targets · ${compactNumber(entry.created_items)} created · ${compactNumber(entry.viewed_items)} viewed · ${compactNumber(entry.purchased_items)} purchased · ${compactNumber((entry.prompted_turns || 0) + (entry.responded_turns || 0))} AI turn events</span>`,
      [`${compactNumber(entry.items)} targets`]
    )
  ));

  renderList("#timelineActorList", "No actor aliases yet.", (data.by_actor || []).slice(0, 36).map((entry) =>
    row(
      entry.actor_alias || "Unknown actor",
      `<span class="muted">${escapeHtml(entry.actor_type || "")} · ${escapeHtml(entry.event_type || "")} · ${escapeHtml(formatDate(entry.first_event_at))} to ${escapeHtml(formatDate(entry.latest_event_at))}</span>`,
      [`${compactNumber(entry.n)} events`]
    )
  ));

  renderList("#timelineTypeList", "No source/type mix yet.", (data.by_type || []).slice(0, 36).map((entry) =>
    row(
      `${entry.event_type} · ${entry.source_system}`,
      `<span class="muted">${escapeHtml(formatDate(entry.first_event_at))} to ${escapeHtml(formatDate(entry.latest_event_at))}</span>`,
      [`${compactNumber(entry.n)} events`]
    )
  ));
}

async function loadTurns() {
  state.turnPlatform = $("#turnPlatformFilter")?.value || "";
  state.turnType = $("#turnTypeFilter")?.value || "";
  state.turnQuery = $("#turnQueryInput")?.value || "";
  const params = new URLSearchParams({
    q: state.turnQuery,
    platform: state.turnPlatform,
    turn_type: state.turnType,
    limit: "180",
  });
  const sourceParams = new URLSearchParams({
    q: state.turnQuery,
    platform: state.turnPlatform,
    limit: "180",
  });
  const [data, sources] = await Promise.all([
    api(`/api/turns?${params.toString()}`),
    api(`/api/turns/sources?${sourceParams.toString()}`),
  ]);
  renderTurns(data);
  renderTurnSources(sources);
}

function renderTurns(data) {
  const counts = data.counts || {};
  const turns = data.turns || [];
  $("#turnMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.turns)} turns</span>
    <span class="chip">${compactNumber(counts.threads)} threads</span>
    <span class="chip">${compactNumber(counts.messages)} messages</span>
    <span class="chip">${compactNumber(counts.assets)} assets</span>
    <span class="chip">${compactNumber(counts.cards)} cards</span>
  `;
  $("#turnBrief").innerHTML = `<p>${escapeHtml(data.summary || "Hapa Turn layer not imported yet.")}</p>`;

  renderPagedList("#turnList", "No Hapa Turns match this filter.", turns.map((turn) =>
    row(
      turn.objective || turn.thread_title || turn.turn_id,
      `${turn.snippet || escapeHtml(shortText(turn.model_response_summary || turn.user_excerpt || "", 220))}<br><span class="muted">${escapeHtml(turn.thread_title || "")} · ${escapeHtml(formatDate(turn.turn_started_at))}</span>`,
      [turn.platform, turn.turn_type, turn.model_slug || turn.thread_model_display || "model", `#${turn.turn_index}`],
      () => inspectTurn(turn.turn_id)
    )
  ), "turns", PAGE_SIZE.turns);

  renderList("#turnPlatformList", "No platform mix yet.", (data.by_platform || []).map((entry) =>
    row(entry.platform, `<span class="muted">${compactNumber(entry.threads)} threads</span>`, [`${compactNumber(entry.turns)} turns`])
  ));

  renderList("#turnTypeList", "No type mix yet.", (data.by_type || []).slice(0, 30).map((entry) =>
    row(entry.turn_type, `<span class="muted">avg Hapa relevance ${Number(entry.avg_hapa || 0).toFixed(2)}</span>`, [`${compactNumber(entry.turns)} turns`])
  ));

  renderList("#turnModelList", "No model mix yet.", (data.by_model || []).slice(0, 30).map((entry) =>
    row(entry.model_slug || "unknown", `<span class="muted">${escapeHtml(entry.platform || "")}</span>`, [`${compactNumber(entry.turns)} turns`])
  ));

  if (turns.length && !state.selectedTurn) {
    inspectTurn(turns[0].turn_id, false).catch(() => {});
  }
}

function sourceStatusLabel(thread) {
  const status = thread.payload_decode_status || "";
  if (status.includes("opaque")) return "opaque source";
  if (Number(thread.turn_count || 0) > 0) return "cards recovered";
  return "source-only";
}

function renderTurnSources(data) {
  const threads = data.threads || [];
  renderPagedList("#turnSourceList", "No source-backed AI threads match this filter.", threads.map((thread) => {
    const sourcePath = thread.source_path || thread.source_record_path || "";
    const status = sourceStatusLabel(thread);
    return row(
      thread.title || thread.thread_id,
      `<span class="muted">${escapeHtml(formatDate(thread.updated_at_source || thread.created_at_source))} · ${escapeHtml(thread.source_type || "thread metadata")}</span><br><span class="muted">${escapeHtml(shortText(sourcePath, 140))}</span>`,
      [
        thread.platform,
        thread.model_display || "model unknown",
        `${compactNumber(thread.turn_count)} turns`,
        status,
      ],
      () => inspectTurnSource(thread)
    );
  }), "turnSources", PAGE_SIZE.turnSources);
}

function inspectTurnSource(thread) {
  const modelCandidates = (thread.model_candidates || []).slice(0, 16);
  const workspaceDirs = (thread.workspace_dirs || []).slice(0, 8);
  const sourcePath = thread.source_path || thread.source_record_path || "";
  const status = sourceStatusLabel(thread);
  $("#turnSourceInspector").innerHTML = `
    <p class="panel-title">Source Inspector</p>
    <h2>${escapeHtml(thread.title || thread.thread_id)}</h2>
    <p class="muted">${escapeHtml(thread.platform)} · ${escapeHtml(thread.model_display || "")} · ${escapeHtml(formatDate(thread.updated_at_source || thread.created_at_source))}</p>
    <div class="rank-line">
      <span class="chip hot">${escapeHtml(status)}</span>
      <span class="chip">${compactNumber(thread.message_count)} messages</span>
      <span class="chip">${compactNumber(thread.turn_count)} turns</span>
      <span class="chip">${compactNumber(thread.asset_count)} assets</span>
    </div>
    <h3>Model Candidates</h3>
    <div class="chips">${modelCandidates.map((model) => `<span class="chip">${escapeHtml(model)}</span>`).join("") || "<span class=\"muted\">No model candidates recorded.</span>"}</div>
    <h3>Source Boundary</h3>
    <p class="row-desc evidence">${escapeHtml(thread.payload_decode_status || "Source metadata was imported. No decode warning was recorded.")}</p>
    <h3>Source Path</h3>
    <code>${escapeHtml(sourcePath)}</code>
    <h3>Workspaces</h3>
    ${workspaceDirs.map((dir) => `<p class="row-desc">${escapeHtml(dir)}</p>`).join("") || "<p class=\"muted\">No workspace path recorded.</p>"}
    <h3>Source Metadata</h3>
    <pre class="full-response">${escapeHtml(JSON.stringify(thread.metadata || {}, null, 2))}</pre>
  `;
}

function renderTurnAssets(assets = []) {
  if (!assets.length) return "<p class=\"muted\">No images, files, audio, or video are attached to this turn.</p>";
  return `
    <div class="asset-grid">
      ${assets.map((asset) => {
        const name = asset.original_name || asset.export_asset_id || asset.asset_id;
        const media = asset.media_type || "file";
        const href = asset.retrieve_url || "#";
        const preview = media === "image" && asset.thumbnail_url
          ? `<img class="asset-thumb" src="${escapeHtml(asset.thumbnail_url)}" alt="${escapeHtml(name)}" loading="lazy" />`
          : `<div class="asset-icon">${escapeHtml(media.slice(0, 5).toUpperCase())}</div>`;
        return `
          <a class="asset-card" href="${escapeHtml(href)}" target="_blank" rel="noreferrer">
            ${preview}
            <span class="asset-name">${escapeHtml(shortText(name, 54))}</span>
            <span class="asset-meta">${escapeHtml(asset.mime_type || media)}${asset.size_bytes ? ` · ${escapeHtml(formatBytes(asset.size_bytes))}` : ""}</span>
          </a>
        `;
      }).join("")}
    </div>
  `;
}

async function inspectTurn(turnId, switchView = true) {
  const data = await api(`/api/turns/${encodeURIComponent(turnId)}`);
  state.selectedTurn = data;
  const card = data.card || {};
  const lineage = data.lineage || {};
  const fullJsonUrl = `/api/turns/${encodeURIComponent(data.turn_id)}/full`;
  const fullTextUrl = `/api/turns/${encodeURIComponent(data.turn_id)}/response.txt`;
  $("#turnInspector").innerHTML = `
    <p class="panel-title">Turn Inspector</p>
    <h2>${escapeHtml(data.objective || data.thread_title || data.turn_id)}</h2>
    <p class="muted">${escapeHtml(data.platform)} · ${escapeHtml(data.thread_title || "")} · ${escapeHtml(data.model_slug || data.thread_model_display || "")} · ${escapeHtml(formatDate(data.turn_started_at))}</p>
    <div class="rank-line">
      <span class="chip hot">${escapeHtml(data.turn_type || "turn")}</span>
      <span class="chip">#${escapeHtml(data.turn_index)}</span>
      <span class="chip">hapa ${Number(data.hapa_relevance_score || 0).toFixed(2)}</span>
    </div>
    <div class="chips">${(data.topic_labels || []).slice(0, 12).map((t) => `<span class="chip">${escapeHtml(t)}</span>`).join("")}</div>
    <h3>User Turn</h3>
    <p class="row-desc evidence">${escapeHtml(shortText(data.user_text || data.user_excerpt || "", 1600))}</p>
    <h3>Model Summary</h3>
    <p class="row-desc evidence">${escapeHtml(data.model_response_summary || "")}</p>
    <h3>Reusable Signals</h3>
    ${["decision_summary", "work_summary", "reusable_insight", "personality_signal", "taste_signal", "skill_signal", "relationship_signal"].map((key) => data[key] ? `<p class="row-desc"><strong>${escapeHtml(key.replaceAll("_", " "))}</strong>: ${escapeHtml(data[key])}</p>` : "").join("") || "<p class=\"muted\">No reusable signal extracted yet.</p>"}
    <h3>Turns To Results Lineage</h3>
    <div class="lineage-mini">
      <span class="chip">${compactNumber((lineage.learning_links || []).length)} learned sources</span>
      <span class="chip">${compactNumber((lineage.result_links || []).length)} results</span>
      <span class="chip">${compactNumber((lineage.wisdom_cards || []).length)} wisdom cards</span>
    </div>
    ${(lineage.wisdom_cards || []).slice(0, 2).map((card) => `<p class="row-desc evidence">${escapeHtml(card.title)} · ${escapeHtml(shortText(card.teaching_summary || "", 180))}</p>`).join("") || "<p class=\"muted\">No turn-result lineage links yet.</p>"}
    <h3>Hapa Turn Card Prompt</h3>
    <p class="row-desc evidence">${escapeHtml(card.image_prompt || "")}</p>
    <h3>Assets</h3>
    ${renderTurnAssets(data.assets || [])}
    <h3>Full Response</h3>
    <div class="link-row">
      <a href="${escapeHtml(fullJsonUrl)}" target="_blank" rel="noreferrer">API JSON</a>
      <a href="${escapeHtml(fullTextUrl)}" target="_blank" rel="noreferrer">Plain text</a>
    </div>
    <pre class="full-response">${escapeHtml(data.assistant_text || "")}</pre>
    <h3>Source Ref</h3>
    <code>${escapeHtml(data.full_response_ref || card.source_ref || "")}</code>
    <h3>Nearby Turns</h3>
    ${(data.nearby_turns || []).map((turn) => `<p class="row-desc">${escapeHtml(turn.turn_index)} · ${escapeHtml(shortText(turn.objective || turn.model_response_summary || "", 150))}</p>`).join("")}
  `;
  if (switchView) activate("turns");
}

async function loadLineage() {
  state.lineageQuery = $("#lineageQueryInput")?.value || "";
  const params = new URLSearchParams({
    q: state.lineageQuery,
    limit: "80",
  });
  const data = await api(`/api/turn-lineage?${params.toString()}`);
  state.lineage = data;
  renderLineage(data);
}

function inspectWisdomCard(card, switchView = true) {
  const turnId = (card.source_turn_ids || [])[0];
  const learning = (state.lineage?.learning_links || []).filter((link) => (card.learning_link_ids || []).includes(link.link_id));
  const results = (state.lineage?.result_links || []).filter((link) => (card.result_link_ids || []).includes(link.link_id));
  $("#lineageInspector").innerHTML = `
    <p class="panel-title">Wisdom Card</p>
    <h2>${escapeHtml(card.title)}</h2>
    <div class="rank-line">
      <span class="chip hot">${escapeHtml(card.card_type || "wisdom")}</span>
      <span class="chip">score ${Number(card.score || 0).toFixed(2)}</span>
    </div>
    <div class="chips">${(card.tags || []).map((tag) => `<span class="chip">${escapeHtml(tag)}</span>`).join("")}</div>
    <h3>Compressed Lesson</h3>
    <p class="row-desc evidence">${escapeHtml(card.teaching_summary || "")}</p>
    <h3>Principle</h3>
    <p class="row-desc">${escapeHtml(card.principle || "")}</p>
    <h3>Why It Matters</h3>
    <p class="row-desc">${escapeHtml(card.why_it_matters || "")}</p>
    <h3>Learned From</h3>
    ${learning.map((link) => `<p class="row-desc evidence">${escapeHtml(link.source_title || link.source_id)} · ${escapeHtml(link.source_system || link.source_type)} · ${Number(link.score || 0).toFixed(2)}</p>`).join("") || "<p class=\"muted\">Open the turn for full learning links.</p>"}
    <h3>Resulted In</h3>
    ${results.map((link) => `<p class="row-desc evidence">${escapeHtml(link.result_title || link.result_id)} · ${escapeHtml(link.result_source_system || link.result_type)} · ${Number(link.score || 0).toFixed(2)}</p>`).join("") || "<p class=\"muted\">Open the turn for full result links.</p>"}
    <h3>Card Prompt</h3>
    <p class="row-desc evidence">${escapeHtml(card.prompt_text || "")}</p>
    <div class="link-row">
      ${turnId ? `<button type="button" id="openWisdomTurn">Open source turn</button>` : ""}
    </div>
  `;
  $("#openWisdomTurn")?.addEventListener("click", () => inspectTurn(turnId));
  if (switchView) activate("lineage");
}

function inspectLineageLink(link, side, switchView = true) {
  const isLearning = side === "learning";
  const title = isLearning ? link.source_title || link.source_id : link.result_title || link.result_id;
  const system = isLearning ? link.source_system || link.source_type : link.result_source_system || link.result_type;
  const targetType = isLearning ? link.source_type : link.result_type;
  const targetId = isLearning ? link.source_id : link.result_id;
  $("#lineageInspector").innerHTML = `
    <p class="panel-title">${isLearning ? "Learning Link" : "Result Link"}</p>
    <h2>${escapeHtml(title)}</h2>
    <p class="muted">${escapeHtml(system || "")} · ${escapeHtml(link.relation_type || "")}</p>
    <div class="rank-line">
      <span class="chip hot">score ${Number(link.score || 0).toFixed(2)}</span>
      <span class="chip">${escapeHtml(link.platform || "")}</span>
      <span class="chip">${escapeHtml(link.turn_type || "")}</span>
    </div>
    <div class="chips">${(link.match_terms || []).slice(0, 12).map((term) => `<span class="chip">${escapeHtml(term)}</span>`).join("")}</div>
    <h3>Evidence</h3>
    <p class="row-desc evidence">${escapeHtml(link.evidence_text || "")}</p>
    <h3>Turn</h3>
    <p class="row-desc">${escapeHtml(link.objective || link.thread_title || link.turn_id)}</p>
    <div class="link-row">
      <button type="button" id="openLineageTurn">Open turn</button>
      ${targetType === "item" ? `<button type="button" id="openLineageItem">Open item</button>` : ""}
      ${targetType === "article" ? `<button type="button" id="openLineageArticle">Open article</button>` : ""}
    </div>
  `;
  $("#openLineageTurn")?.addEventListener("click", () => inspectTurn(link.turn_id));
  $("#openLineageItem")?.addEventListener("click", () => inspectItem(targetId));
  $("#openLineageArticle")?.addEventListener("click", () => inspectArticle(targetId));
  if (switchView) activate("lineage");
}

function renderLineage(data) {
  const counts = data.counts || {};
  $("#lineageMeta").innerHTML = `
    <span class="chip hot">${compactNumber(counts.learning_links)} learned</span>
    <span class="chip">${compactNumber(counts.result_links)} results</span>
    <span class="chip">${compactNumber(counts.wisdom_cards)} wisdom</span>
    <span class="chip">${compactNumber(counts.turns_with_lineage)} turns</span>
  `;
  $("#lineageBrief").innerHTML = `
    <p>${escapeHtml(data.summary || "Turn-result lineage has not been built yet.")}</p>
    ${data.latest_run?.summary ? `<p class="muted">${escapeHtml(data.latest_run.summary)}</p>` : ""}
  `;
  renderPagedList("#wisdomCardList", "No wisdom cards match this lineage query.", (data.wisdom_cards || []).map((card) =>
    row(
      card.title,
      `${escapeHtml(shortText(card.teaching_summary || "", 220))}<br><span class="muted">${escapeHtml((card.tags || []).slice(0, 5).join(" · "))}</span>`,
      [card.card_type, `score ${Number(card.score || 0).toFixed(1)}`],
      () => inspectWisdomCard(card)
    )
  ), "wisdomCards", PAGE_SIZE.wisdomCards);
  renderPagedList("#lineageTurnList", "No turns match this lineage query.", (data.turns || []).map((turn) =>
    row(
      turn.objective || turn.thread_title || turn.turn_id,
      `${escapeHtml(shortText(turn.model_response_summary || turn.user_excerpt || "", 190))}<br><span class="muted">${escapeHtml(turn.platform || "")} · ${escapeHtml(turn.turn_type || "")}</span>`,
      [`${compactNumber(turn.learning_link_count)} learned`, `${compactNumber(turn.result_link_count)} results`, `hapa ${Number(turn.hapa_relevance_score || 0).toFixed(2)}`],
      () => inspectTurn(turn.turn_id)
    )
  ), "lineageTurns", PAGE_SIZE.lineageTurns);
  renderPagedList("#lineageLearningList", "No learning links match this lineage query.", (data.learning_links || []).map((link) =>
    row(
      link.source_title || link.source_id,
      `${escapeHtml(shortText(link.evidence_text || link.objective || "", 180))}<br><span class="muted">${escapeHtml(link.objective || link.thread_title || "")}</span>`,
      [link.source_type, link.source_system || link.medium || "source", `score ${Number(link.score || 0).toFixed(1)}`],
      () => inspectLineageLink(link, "learning")
    )
  ), "lineageLearning", PAGE_SIZE.lineageLearning);
  renderPagedList("#lineageResultList", "No result links match this lineage query.", (data.result_links || []).map((link) =>
    row(
      link.result_title || link.result_id,
      `${escapeHtml(shortText(link.evidence_text || link.objective || "", 180))}<br><span class="muted">${escapeHtml(link.objective || link.thread_title || "")}</span>`,
      [link.result_type, link.result_source_system || link.result_medium || "result", `score ${Number(link.score || 0).toFixed(1)}`],
      () => inspectLineageLink(link, "result")
    )
  ), "lineageResults", PAGE_SIZE.lineageResults);
  renderList("#lineageLearningMix", "No learning mix yet.", (data.by_learning_source || []).map((entry) =>
    row(`${entry.source_type} · ${entry.source_system || "profile"}`, `<span class="muted">${escapeHtml(entry.relation_type || "")} · avg ${Number(entry.avg_score || 0).toFixed(2)}</span>`, [`${compactNumber(entry.n)} links`])
  ));
  renderList("#lineageResultMix", "No result mix yet.", (data.by_result_type || []).map((entry) =>
    row(`${entry.result_type} · ${entry.result_source_system || "result"}`, `<span class="muted">${escapeHtml(entry.relation_type || "")} · avg ${Number(entry.avg_score || 0).toFixed(2)}</span>`, [`${compactNumber(entry.n)} links`])
  ));
  if ((data.wisdom_cards || []).length) {
    inspectWisdomCard(data.wisdom_cards[0], false);
  }
}

async function refreshLineage() {
  const status = $("#lineageRefreshStatus");
  status.textContent = "Refreshing...";
  try {
    const result = await api("/api/turn-lineage/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: $("#lineageQueryInput")?.value || "", limit: 1200, wisdom_limit: 80 }),
    });
    status.textContent = result.summary || "Lineage refreshed.";
    resetPages(["wisdomCards", "lineageTurns", "lineageLearning", "lineageResults"]);
    await loadLineage();
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadArticles() {
  const data = await api("/api/articles");
  renderPagedList("#articleList", "No wiki articles yet.", data.articles.map((article) =>
    row(article.title, escapeHtml(article.summary), [article.article_type], () => inspectArticle(article.slug))
  ), "articles", PAGE_SIZE.articles);
}

async function inspectArticle(slug) {
  const article = await api(`/api/articles/${encodeURIComponent(slug)}`);
  $("#articleInspector").innerHTML = `
    <p class="panel-title">${escapeHtml(article.article_type)}</p>
    <div class="article-body">${markdownToHtml(article.body_md)}</div>
    <h3>Attribution evidence</h3>
    ${(article.attribution_evidence?.attributions || []).map((entry) => `
      <p class="row-desc">${escapeHtml(entry.original.role)} · ${escapeHtml(entry.display)}</p>
      ${entry.revocations?.length ? `<p class="muted">Correction revoked; original attribution retained.</p>` : ""}
      ${entry.stale_annotation ? `<p class="muted">Correction no longer matches the original record; reconciliation required.</p>` : ""}
    `).join("") || '<p class="muted">No recorded attribution for this article.</p>'}
    <p class="muted">Separate review evidence is retained. These labels do not establish human approval or comprehension.</p>
  `;
  activate("articles");
}

function protocolGroupLabel(article) {
  const haystack = `${article.slug || ""} ${article.title || ""} ${article.article_type || ""} ${article.summary || ""}`.toLowerCase();
  if (haystack.includes("protocol-card") || article.slug === "hapa-protocol-cards") return "Protocol Cards";
  if (haystack.includes("sequential") || haystack.includes("for the throat") || haystack.includes("every which way") || haystack.includes("with flair")) return "Sequential Passes";
  return "Primary Protocols";
}

function protocolRow(article, compact = false) {
  const group = article.protocol_group || protocolGroupLabel(article);
  const chips = [group, article.article_type].filter(Boolean);
  const imageUrl = article.thumbnail_url || article.hero_url || "";
  if (!imageUrl) {
    return row(
      article.title,
      compact ? `<span class="muted">${escapeHtml(article.article_type || "")}</span>` : escapeHtml(article.summary || ""),
      chips,
      () => inspectProtocol(article.slug)
    );
  }
  const el = document.createElement("div");
  el.className = "row media-row protocol-card-row";
  el.tabIndex = 0;
  el.innerHTML = `
    <img class="media-row-thumb" src="${nodeCapabilityImage(imageUrl)}" alt="" loading="lazy" />
    <div class="row-title">${escapeHtml(article.title)}</div>
    <div class="row-desc">${compact ? `<span class="muted">${escapeHtml(article.article_type || "")}</span>` : escapeHtml(article.summary || "")}</div>
    <div class="chips">${chips.map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
  `;
  el.addEventListener("click", () => inspectProtocol(article.slug));
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter") inspectProtocol(article.slug);
  });
  return el;
}

async function loadProtocols() {
  const data = await api("/api/protocols");
  const articles = data.articles || [];
  const groups = articles.reduce((acc, article) => {
    const group = article.protocol_group || protocolGroupLabel(article);
    (acc[group] ||= []).push(article);
    return acc;
  }, {});
  const groupText = ["Sequential Passes", "Protocol Cards", "Primary Protocols"]
    .map((group) => `${groups[group]?.length || 0} ${group.toLowerCase()}`)
    .join(" / ");
  const meta = $("#protocolMeta");
  if (meta) meta.textContent = `${compactNumber(articles.length)} protocols · ${groupText}`;
  renderList("#protocolSequentialList", "No sequential pass protocols found.", (groups["Sequential Passes"] || []).map((article) => protocolRow(article, true)));
  renderList("#protocolCardList", "No protocol card index found.", (groups["Protocol Cards"] || []).map((article) => protocolRow(article, true)));
  renderList("#protocolPrimaryList", "No primary protocols found.", (groups["Primary Protocols"] || []).slice(0, 8).map((article) => protocolRow(article, true)));
  renderPagedList("#protocolList", "No protocols found.", articles.map((article) => protocolRow(article)), "protocols", PAGE_SIZE.protocols);
  if (articles.length && $("#protocolInspector") && !$("#protocolInspector").dataset.slug) {
    await inspectProtocol(articles[0].slug, false);
  }
}

async function inspectProtocol(slug, switchView = true) {
  const article = await api(`/api/articles/${encodeURIComponent(slug)}`);
  const inspector = $("#protocolInspector");
  inspector.dataset.slug = slug;
  const heroUrl = article.hero_url || article.thumbnail_url || "";
  inspector.innerHTML = `
    <p class="panel-title">${escapeHtml(article.article_type)}</p>
    ${heroUrl ? `
      <div class="article-hero">
        <img src="${nodeCapabilityImage(heroUrl)}" alt="" loading="eager" fetchpriority="high" decoding="async" />
        <span>${escapeHtml(article.protocol_group || protocolGroupLabel(article))}</span>
      </div>
    ` : ""}
    <div class="article-body">${markdownToHtml(article.body_md)}</div>
  `;
  if (switchView) activate("protocols");
}

function productionKpi(label, value, detail, tone = "") {
  return `
    <div class="production-kpi ${tone}">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
      <em>${escapeHtml(detail || "")}</em>
    </div>
  `;
}

function productionBar(label, main, detail, chips, value, maxValue) {
  const pct = maxValue ? Math.max(4, Math.min(100, (Number(value || 0) / maxValue) * 100)) : 0;
  return `
    <div class="production-bar-row" style="--fill:${pct.toFixed(2)}%">
      <div class="production-bar-head">
        <strong>${escapeHtml(label || "unknown")}</strong>
        <span>${escapeHtml(main || "")}</span>
      </div>
      <div class="production-bar-track"><i></i></div>
      <div class="production-bar-foot">
        <span>${escapeHtml(detail || "")}</span>
        <div class="chips">${(chips || []).map((chip) => `<span class="chip">${escapeHtml(chip)}</span>`).join("")}</div>
      </div>
    </div>
  `;
}

function renderProductionBars(target, rows, emptyText) {
  const el = $(target);
  if (!el) return;
  if (!rows?.length) {
    el.innerHTML = `<p class="muted">${escapeHtml(emptyText)}</p>`;
    return;
  }
  const maxValue = Math.max(1, ...rows.map((item) => Number(item.known_cost_usd || 0) || Number(item.records || 0)));
  el.innerHTML = rows.map((item) => {
    const value = Number(item.known_cost_usd || 0) || Number(item.records || 0);
    const knownCost = Number(item.known_cost_usd || 0);
    const costLabel = knownCost > 0 || Number(item.unknown_count || 0) === 0 ? formatUsd(knownCost) : "cost pending";
    return productionBar(
      item.label,
      costLabel,
      `${compactNumber(item.records)} records / ${compactNumber(item.unknown_count)} unresolved`,
      [`${compactNumber(item.records)} rec`, `${compactNumber(item.unknown_count)} unknown`],
      value,
      maxValue
    );
  }).join("");
}

function renderProductionSavings(savings) {
  const meta = $("#productionSavingsMeta");
  const kpis = $("#productionSavingsKpis");
  const list = $("#productionSavingsList");
  if (!meta || !kpis || !list) return;
  const scenarios = savings?.scenarios || [];
  const imagenStandard = scenarios.find((item) => item.label === "Imagen 4 Standard") || scenarios[0] || {};
  const veoStandard = scenarios.find((item) => item.label === "Veo 3.1 Standard 4s") || {};
  const inferredMs = Number(savings?.inferred_elapsed_ms || 0);
  const activeMs = Number(savings?.active_gap_ms || 0);
  meta.innerHTML = `
    <span class="chip">${compactNumber(savings?.local_image_count || 0)} local images</span>
    <span class="chip">${compactNumber(savings?.timestamp_records || 0)} timed outputs</span>
  `;
  kpis.innerHTML = [
    productionKpi("Local Images", compactNumber(savings?.local_image_count || 0), `${compactNumber(savings?.unique_outputs || 0)} unique outputs / ${compactNumber(savings?.local_image_records || 0)} rate rows`, "cyan"),
    productionKpi("Avoided Imagen", formatUsd(imagenStandard.avoided_cost_usd || 0), `${escapeHtml(imagenStandard.rate_label || "$0.04/image")} replacement`, "amber"),
    productionKpi("Avoided Veo", formatUsd(veoStandard.avoided_cost_usd || 0), `${escapeHtml(veoStandard.rate_label || "4s loop")} replacement`, "fuchsia"),
    productionKpi("Local Time", inferredMs ? formatDurationMs(inferredMs) : "Unknown", `${activeMs ? `${formatDurationMs(activeMs)} active-gap` : "no per-job runtime"} / ${Number(savings?.avg_elapsed_seconds_per_image || 0).toFixed(1)}s avg`, "green"),
  ].join("");

  const maxAvoided = Math.max(1, ...scenarios.map((item) => Number(item.avoided_cost_usd || 0)));
  list.innerHTML = scenarios.length ? scenarios.map((item) =>
    productionBar(
      item.label,
      formatUsd(item.avoided_cost_usd || 0),
      `would cost ${formatUsd(item.hypothetical_cost_usd || 0)} / local external cost ${formatUsd(item.local_known_cost_usd || 0)}`,
      [item.provider, item.model, item.rate_label],
      item.avoided_cost_usd,
      maxAvoided
    )
  ).join("") : `<p class="muted">No local image savings scenarios yet.</p>`;

  renderList("#productionSavingsProviderList", "No local image provider rows yet.", (savings?.by_provider || []).map((provider) =>
    row(
      provider.label,
      `${compactNumber(provider.records)} local images / ${compactNumber(provider.megapixels)}MP<br><span class="muted">time window ${escapeHtml(formatDurationMs(provider.inferred_elapsed_ms || 0))}; Imagen 4 Standard avoided ${escapeHtml(formatUsd(provider.imagen4_standard_avoided_usd || 0))}</span>`,
      [`avg ${Number(provider.avg_elapsed_seconds_per_image || 0).toFixed(1)}s`, `${formatDurationMs(provider.active_gap_ms || 0)} active-gap`]
    )
  ));
}

async function loadProductionDashboard() {
  const button = $("#refreshProductionDashboard");
  if (button) {
    button.disabled = true;
    button.textContent = "Refreshing...";
  }
  try {
    const data = await api("/api/production-dashboard?limit=80");
    renderProductionDashboard(data);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Refresh";
    }
  }
}

function renderProductionDashboard(data) {
  const cards = data.cards || {};
  const media = data.media || {};
  const cost = data.cost || {};
  const savings = cost.savings || {};
  const time = data.time || {};
  const constraints = data.constraints || {};
  const knownWallMs = Number(time.known_wall_time_ms || 0) + Number(time.queue_wall_time_ms || 0);
  const timeValue = knownWallMs ? formatDurationMs(knownWallMs) : Number(time.output_duration_seconds || 0) ? formatDurationSeconds(time.output_duration_seconds) : "Unknown";
  $("#productionMeta").innerHTML = `
    <span class="chip hot">${escapeHtml(formatDateTime(data.generated_at))}</span>
    <span class="chip">${escapeHtml(formatDateTime(data.sources?.card_rates_updated_at))}</span>
  `;
  $("#productionKpis").innerHTML = [
    productionKpi("Media Created", compactNumber(media.created), `${compactNumber(media.generated_queue_jobs)} generated queue jobs / ${compactNumber(media.rate_media_records)} rated media`, "cyan"),
    productionKpi("Cards", compactNumber(Number(cards.second_brain_turn_cards || 0) + Number(cards.unique_cards || 0)), `${compactNumber(cards.second_brain_turn_cards)} turn cards / ${compactNumber(cards.unique_cards)} rate-covered wiki cards`, "fuchsia"),
    productionKpi("Known Cost", formatUsd(cost.known_cost_usd), `${compactNumber(cost.unknown_count)} records/jobs need reconciliation`, "amber"),
    productionKpi("Time Captured", timeValue, `${compactNumber(time.unknown_wall_time_records)} records missing wall time`, "green"),
    productionKpi("Local Savings", formatUsd((savings.scenarios || []).find((item) => item.label === "Imagen 4 Standard")?.avoided_cost_usd || 0), `${compactNumber(savings.local_image_count || 0)} local images vs Imagen 4`, "amber"),
  ].join("");

  renderProductionSavings(savings);

  const days = (time.by_day || []).slice(-42);
  const maxDayRecords = Math.max(1, ...days.map((day) => Number(day.records || 0)));
  $("#productionTimelineMeta").innerHTML = `
    <span class="chip">${compactNumber(time.days_active)} active days</span>
    <span class="chip">${escapeHtml(formatDateTime(time.last_generated_at))}</span>
  `;
  $("#productionTimeline").innerHTML = days.length ? days.map((day) => {
    const fill = Math.max(4, (Number(day.records || 0) / maxDayRecords) * 100);
    return `
      <div class="production-timeline-row" style="--fill:${fill.toFixed(2)}%">
        <span>${escapeHtml(formatDate(day.date))}</span>
        <div class="production-timeline-track"><i></i></div>
        <strong>${compactNumber(day.records)}</strong>
        <em>${formatUsd(day.known_cost_usd)} / ${compactNumber(day.unknown_count)} unresolved</em>
      </div>
    `;
  }).join("") : `<p class="muted">No dated production records yet.</p>`;

  renderProductionBars("#productionProviderBars", cost.by_provider || [], "No provider cost rows yet.");
  renderProductionBars("#productionTaskBars", media.by_task || [], "No task rows yet.");

  const queueCounts = media.queue?.counts || [];
  renderList("#productionQueueList", "No media queue counts yet.", [
    ...queueCounts.slice(0, 8).map((item) =>
      row(
        `${item.media_type || "media"} / ${item.status || "status"}`,
        `${escapeHtml(item.provider || "")} ${escapeHtml(item.source_model || "")}<br><span class="muted">${escapeHtml(item.throttle_bucket || "")}</span>`,
        [`${compactNumber(item.n)} jobs`, item.best_priority ? `p${item.best_priority}` : "priority n/a"]
      )
    ),
    ...(media.queue?.recent_generated || []).slice(0, 3).map((job) =>
      row(
        job.target_label || job.visual_label || job.job_id,
        `${escapeHtml(shortText(job.prompt_text || job.direction_prompt || "", 150))}<br><span class="muted">${escapeHtml(job.finished_at || job.updated_at || "")}</span>`,
        [job.media_type, job.source_model, "generated"]
      )
    ),
  ]);

  renderList("#productionTimeList", "No timing constraints yet.", [
    row("Generation Window", `${escapeHtml(formatDateTime(time.first_generated_at) || "unknown")} to ${escapeHtml(formatDateTime(time.last_generated_at) || "unknown")}`, [`${compactNumber(time.days_active)} days`]),
    row("Known Runtime", `${escapeHtml(formatDurationMs(time.known_wall_time_ms || 0))} card runtime / ${escapeHtml(formatDurationMs(time.queue_wall_time_ms || 0))} queue runtime`, [`${compactNumber(time.known_wall_time_records)} card records`, `${compactNumber(time.queue_wall_time_jobs)} queue jobs`]),
    row("Output Duration", `${escapeHtml(formatDurationSeconds(time.output_duration_seconds || 0))} generated audio/video duration captured from usage`, [`${compactNumber(time.output_duration_records)} records`]),
    ...((constraints.throttle || []).slice(0, 4).map((bucket) =>
      row(
        bucket.throttle_bucket,
        `${compactNumber(bucket.max_jobs_per_window)} jobs per ${formatDurationSeconds(bucket.window_seconds)} / ${formatDurationSeconds(bucket.min_seconds_between_jobs)} spacing`,
        [bucket.provider, bucket.source_model, bucket.status]
      )
    )),
    row("Reconciliation", `${compactNumber(constraints.unknown_rate_records)} missing card rates / ${compactNumber(cost.media_queue_unknown_cost_jobs)} unpriced media jobs / ${compactNumber(constraints.unknown_wall_time_records)} missing wall time`, ["cost ops"]),
  ]);

  $("#productionRecentMeta").innerHTML = `<span class="chip">${compactNumber((data.recent_rates || []).length)} shown</span>`;
  renderList("#productionRecentList", "No card rate records yet.", (data.recent_rates || []).map((record) => {
    const hasCost = typeof record.costUsd === "number";
    return row(
      record.cardId || record.rateId || "card rate",
      `${escapeHtml(record.task || "")} / ${escapeHtml(record.provider || "unknown")} / ${escapeHtml(record.model || "unknown")}<br><span class="muted">${escapeHtml(shortText(record.basis || "", 170))}</span>`,
      [record.status || "unknown", hasCost ? formatUsd(record.costUsd) : "rate pending", formatDate(record.generatedAt)]
    );
  }));
}

function loraCommandForDataset(dataset) {
  if (!dataset) return "";
  const config = dataset.config || {};
  const adapterPath = `${dataset.dataset_dir || "."}/adapters`;
  return [
    "python3 -m mlx_lm.lora",
    `--model ${dataset.base_model || "Qwen/Qwen3-8B-MLX-4bit"}`,
    "--train",
    `--data ${dataset.dataset_dir || "."}`,
    `--adapter-path ${adapterPath}`,
    `--iters ${config.iters || 600}`,
    `--batch-size ${config.batch_size || 1}`,
    `--learning-rate ${config.learning_rate || "1e-5"}`,
    `--num-layers ${config.num_layers || 16}`,
    config.grad_checkpoint === false ? "" : "--grad-checkpoint",
    config.mask_prompt === false ? "" : "--mask-prompt",
  ].filter(Boolean).join(" ");
}

function renderLoraTraining(data) {
  const latest = data.latest_dataset || null;
  if (!state.selectedLoraDataset && latest?.dataset_id) {
    state.selectedLoraDataset = latest.dataset_id;
  }
  const selected = (data.datasets || []).find((item) => item.dataset_id === state.selectedLoraDataset) || latest;
  if ($("#loraModelInput") && !$("#loraModelInput").value) {
    $("#loraModelInput").value = data.recommended_models?.[0]?.model || "Qwen/Qwen3-8B-MLX-4bit";
  }
  $("#loraMeta").innerHTML = `
    <span class="chip hot">${escapeHtml(data.runtime?.status || "runtime")}</span>
    <span class="chip">${escapeHtml(formatDateTime(data.generated_at))}</span>
  `;
  $("#loraKpis").innerHTML = [
    productionKpi("Datasets", compactNumber(data.counts?.datasets || 0), `${compactNumber(data.counts?.examples || 0)} examples / ${compactNumber(data.counts?.tokens_estimated || 0)} est. tokens`, "cyan"),
    productionKpi("Hapa Cards", compactNumber(data.counts?.sources?.hapa_cards || 0), `${compactNumber(data.counts?.sources?.hapa_card_texts || 0)} card texts`, "fuchsia"),
    productionKpi("Hapa Turns", compactNumber(data.counts?.sources?.ai_chat_turns || 0), `${compactNumber(data.counts?.sources?.hapa_turn_cards || 0)} turn cards`, "cyan"),
    productionKpi("Skills", compactNumber(data.counts?.sources?.turn_skill_examples || 0), `${compactNumber(data.counts?.sources?.knowledge_bodies || 0)} knowledge bodies`, "green"),
    productionKpi("Runs", compactNumber(data.counts?.runs || 0), selected ? `${escapeHtml(selected.base_model || "")}` : "no dataset selected", "amber"),
  ].join("");

  const byTask = data.latest_examples_by_task || [];
  const maxTask = Math.max(1, ...byTask.map((item) => Number(item.examples || 0)));
  $("#loraDatasetMeta").innerHTML = selected ? `
    <span class="chip">${escapeHtml(selected.status || "dataset")}</span>
    <span class="chip">${compactNumber(selected.counts?.tokens_estimated || 0)} tokens</span>
  ` : `<span class="chip">no dataset</span>`;
  $("#loraTaskBars").innerHTML = byTask.length ? byTask.map((item) =>
    productionBar(
      item.task,
      `${compactNumber(item.examples)} examples`,
      `${compactNumber(item.token_estimate || 0)} est. tokens / avg quality ${Number(item.avg_quality || 0).toFixed(2)}`,
      [item.task],
      item.examples,
      maxTask
    )
  ).join("") : `<p class="muted">No mined LoRA examples yet.</p>`;

  renderList("#loraRuntimeList", "No runtime telemetry yet.", [
    row("MLX", data.runtime?.mlx_available ? "mlx import available" : "mlx import missing", [data.runtime?.mlx_available ? "ready" : "missing"]),
    row("MLX-LM", data.runtime?.mlx_lm_available ? (data.runtime?.mlx_lm_command || "python module") : data.runtime?.install_command, [data.runtime?.status || "unknown"]),
    row("Mac Studio", `${escapeHtml(data.hardware?.chip || "Apple Silicon")} / ${escapeHtml(data.hardware?.memory_gb || "?")} GB`, [`${data.hardware?.performance_cores || "?"}P`, `${data.hardware?.efficiency_cores || "?"}E`]),
    row("Queue", escapeHtml(data.hardware?.queue_policy || ""), ["local"]),
  ]);

  renderList("#loraDatasetList", "No datasets mined yet.", (data.datasets || []).map((dataset) =>
    row(
      dataset.name || dataset.dataset_id,
      `${escapeHtml(dataset.base_model || "")}<br><span class="muted">${escapeHtml(dataset.dataset_dir || "")}</span>`,
      [
        dataset.dataset_id === state.selectedLoraDataset ? "selected" : "dataset",
        `${compactNumber(dataset.counts?.examples || 0)} ex`,
        `${compactNumber(dataset.splits?.train || 0)} train`,
        formatDateTime(dataset.created_at),
      ],
      () => {
        state.selectedLoraDataset = dataset.dataset_id;
        $("#loraCommandPreview").textContent = loraCommandForDataset(dataset);
        loadLoraTraining();
      }
    )
  ));

  renderList("#loraRunList", "No training runs yet.", (data.runs || []).map((run) =>
    row(
      run.status || run.run_id,
      `${escapeHtml(run.base_model || "")}<br><span class="muted">${escapeHtml(run.adapter_path || "")}</span>`,
      [run.status || "run", run.metrics?.train_loss_last ? `loss ${run.metrics.train_loss_last}` : "no metrics", formatDateTime(run.created_at)]
    )
  ));

  const design = data.design || {};
  renderList("#loraDesignList", "No design contract loaded.", [
    row("Stance", escapeHtml(design.stance || ""), ["adapter + retrieval"]),
    row("Profiles", escapeHtml((design.profiles || []).join(", ")), ["tasks"]),
    row("Format", escapeHtml(design.data_format || ""), ["jsonl"]),
    ...((design.constraints || []).slice(0, 3).map((item) => row("Constraint", escapeHtml(item), ["guardrail"]))),
  ]);
  $("#loraCommandPreview").textContent = selected ? loraCommandForDataset(selected) : "";
}

async function loadLoraTraining() {
  const button = $("#refreshLoraTraining");
  if (button) {
    button.disabled = true;
    button.textContent = "Refreshing...";
  }
  try {
    const data = await api("/api/lora-training?limit=20");
    renderLoraTraining(data);
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Refresh";
    }
  }
}

async function mineLoraDataset() {
  const button = $("#mineLoraDataset");
  if (button) {
    button.disabled = true;
    button.textContent = "Mining...";
  }
  try {
    const result = await api("/api/lora-training/mine", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        base_model: $("#loraModelInput")?.value || "Qwen/Qwen3-8B-MLX-4bit",
        limit: Number($("#loraLimitInput")?.value || 600),
      }),
    });
    state.selectedLoraDataset = result.dataset?.dataset_id || state.selectedLoraDataset;
    $("#loraCommandPreview").textContent = (result.command_preview || []).join(" ");
    await loadLoraTraining();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Mine";
    }
  }
}

async function runLoraPipeline() {
  const button = $("#runLoraPipeline");
  if (button) {
    button.disabled = true;
    button.textContent = "Running...";
  }
  try {
    const result = await api("/api/lora-training/pipeline", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "Hapa Card LoRA Pipeline",
        base_model: $("#loraModelInput")?.value || "Qwen/Qwen3-8B-MLX-4bit",
        limit: Number($("#loraLimitInput")?.value || 600),
        include_cards: true,
        execute: false,
      }),
    });
    state.selectedLoraDataset = result.dataset?.dataset_id || state.selectedLoraDataset;
    $("#loraCommandPreview").textContent = (result.command || []).join(" ");
    await loadLoraTraining();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Pipeline";
    }
  }
}

async function dryRunLoraTraining() {
  const button = $("#dryRunLoraTraining");
  if (button) {
    button.disabled = true;
    button.textContent = "Dry Running...";
  }
  try {
    const result = await api("/api/lora-training/train", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dataset_id: state.selectedLoraDataset || "",
        base_model: $("#loraModelInput")?.value || "",
        execute: false,
      }),
    });
    $("#loraCommandPreview").textContent = (result.command || []).join(" ");
    await loadLoraTraining();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "Dry Run";
    }
  }
}

async function loadMediaQueue() {
  const params = new URLSearchParams({
    status: state.mediaQueueStatus || "",
    media_type: state.mediaQueueType || "",
    target_type: state.mediaQueueTarget || "",
    q: state.mediaQueueQuery || "",
    limit: "160",
  });
  const data = await api(`/api/media-queue?${params.toString()}`);
  renderMediaQueue(data);
}

function mediaJobThumb(job) {
  const url = job.output_url || job.image_url || job.thumbnail_url;
  if (url) {
    return `<a class="media-thumb-link" href="${escapeHtml(url)}" target="_blank" rel="noreferrer"><img class="media-thumb" src="${escapeHtml(url)}" alt=""></a>`;
  }
  return `<div class="media-thumb media-thumb-empty">${escapeHtml((job.media_type || "media").slice(0, 5))}</div>`;
}

function renderMediaQueue(data) {
  $("#mediaQueueCounts").innerHTML = (data.counts || []).map((item) => `
    <div class="metric-row">
      <span>${escapeHtml(item.media_type)} / ${escapeHtml(item.status)}</span>
      <strong>${compactNumber(item.n)}</strong>
      <em>${escapeHtml(item.throttle_bucket || "")}</em>
    </div>
  `).join("") || `<p class="muted">No queue jobs yet.</p>`;
  $("#mediaThrottleList").innerHTML = (data.throttle || []).map((bucket) => `
    <div class="row">
      <div class="row-title">${escapeHtml(bucket.throttle_bucket)}</div>
      <div class="row-desc">${escapeHtml(bucket.status)} / ${compactNumber(bucket.window_job_count)} of ${compactNumber(bucket.max_jobs_per_window)} this window / ${compactNumber(bucket.min_seconds_between_jobs)}s spacing</div>
      <div class="chips"><span class="chip">${escapeHtml(bucket.media_type)}</span><span class="chip">${escapeHtml(bucket.source_model)}</span></div>
    </div>
  `).join("") || `<p class="muted">No throttle buckets yet.</p>`;
  $("#mediaRunList").innerHTML = (data.recent_runs || []).map((run) => `
    <div class="row">
      <div class="row-title">${escapeHtml(run.action)} / ${escapeHtml(run.status)}</div>
      <div class="row-desc">${escapeHtml(shortText(run.summary, 120))}</div>
      <div class="chips"><span class="chip">${escapeHtml(formatDate(run.created_at))}</span></div>
    </div>
  `).join("") || `<p class="muted">No run history yet.</p>`;
  const jobs = (data.jobs || []).map((job) => {
    const desc = `
      <div class="media-job-row">
        ${mediaJobThumb(job)}
        <div>
          <div>${escapeHtml(shortText(job.prompt_text || job.direction_prompt, 230))}</div>
          <div class="rank-line">
            <span class="chip">${escapeHtml(job.status)}</span>
            <span class="chip">${escapeHtml(job.target_type)}</span>
            <span class="chip">${escapeHtml(job.throttle_bucket)}</span>
            <span class="chip">p${escapeHtml(job.priority)}</span>
          </div>
          ${job.output_url ? `<a href="${escapeHtml(job.output_url)}" target="_blank" rel="noreferrer">${escapeHtml(job.output_url)}</a>` : ""}
        </div>
      </div>
    `;
    return row(job.target_label || job.visual_label || job.job_id, desc, [job.media_type, job.asset_role], () => inspectMediaJob(job));
  });
  renderPagedList("#mediaJobList", "No media jobs match this filter.", jobs, "mediaJobs", PAGE_SIZE.mediaJobs);
}

function inspectMediaJob(job) {
  $("#mediaQueueInspector").innerHTML = `
    <p class="panel-title">${escapeHtml(job.media_type)} / ${escapeHtml(job.status)}</p>
    ${mediaJobThumb(job)}
    <h3>${escapeHtml(job.target_label || job.visual_label || job.job_id)}</h3>
    <p class="muted">${escapeHtml(job.job_id)}</p>
    <div class="chips">
      <span class="chip">${escapeHtml(job.target_type)}</span>
      <span class="chip">${escapeHtml(job.asset_role)}</span>
      <span class="chip">${escapeHtml(job.throttle_bucket)}</span>
      <span class="chip">attempt ${escapeHtml(job.attempts || 0)}</span>
    </div>
    <p class="panel-title">Prompt</p>
    <pre>${escapeHtml(job.prompt_text || "")}</pre>
    ${job.direction_prompt ? `<p class="panel-title">Video Direction</p><pre>${escapeHtml(job.direction_prompt)}</pre>` : ""}
    ${job.bruce_lee_compression ? `<p class="panel-title">Bruce Lee Compression</p><p>${escapeHtml(job.bruce_lee_compression)}</p>` : ""}
    ${job.output_url ? `<p><a href="${escapeHtml(job.output_url)}" target="_blank" rel="noreferrer">Open generated asset</a></p>` : ""}
  `;
}

async function seedMediaQueue() {
  $("#mediaQueueInspector").innerHTML = `<p class="panel-title">Seeding</p><p class="muted">Building queue jobs from the current prompt registry.</p>`;
  const result = await api("/api/media-queue/seed", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ include_video: true }),
  });
  $("#mediaQueueInspector").innerHTML = `<p class="panel-title">Seeded</p><pre>${escapeHtml(JSON.stringify(result.counts || result, null, 2))}</pre>`;
  await Promise.all([loadMediaQueue(), api("/api/stats").then(renderStats)]);
}

async function claimMediaJob() {
  const result = await api("/api/media-queue/claim", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ limit: 1, media_type: state.mediaQueueType || "image", target_type: state.mediaQueueTarget || "" }),
  });
  const claimed = result.claimed || [];
  if (claimed.length) {
    inspectMediaJob(claimed[0]);
  } else {
    $("#mediaQueueInspector").innerHTML = `<p class="panel-title">No Claim</p><p class="muted">${escapeHtml(result.summary || "No jobs claimed.")}</p>`;
  }
  await loadMediaQueue();
}

function activate(view) {
  $$(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.view === view));
  const activeSection = document.getElementById(`view-${view}`);
  $$(".view").forEach((section) => section.classList.toggle("active", section === activeSection));
  if (window.innerWidth <= 980) {
    window.setTimeout(() => {
      const top = activeSection ? activeSection.getBoundingClientRect().top + window.scrollY - 88 : 0;
      window.scrollTo({ top: Math.max(0, top), behavior: "auto" });
    }, 80);
  }
  window.dispatchEvent(new CustomEvent("hapa:view-activated", { detail: { view } }));
}

function bind() {
  $("#runSearch").addEventListener("click", () => runContext($("#queryInput").value));
  $("#queryInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runContext($("#queryInput").value);
  });
  $("#searchMode").addEventListener("change", () => runContext($("#queryInput").value));
  $("#contextMediumFilter").addEventListener("change", () => runContext($("#queryInput").value));
  $("#contextSourceFilter").addEventListener("change", () => runContext($("#queryInput").value));
  $("#mediumFilter").addEventListener("change", () => {
    resetPage("items");
    loadItems();
  });
  $("#sourceFilter").addEventListener("change", () => {
    resetPage("items");
    loadItems();
  });
  $("#refreshTopicGroups")?.addEventListener("click", refreshTopicGroups);
  $("#timelineEventFilter")?.addEventListener("change", () => {
    resetPages(["timeline", "timelineMetrics"]);
    loadTimeline();
  });
  $("#timelineLayerFilter")?.addEventListener("change", () => {
    resetPages(["timeline", "timelineMetrics"]);
    state.timelineVector = "";
    if ($("#timelineVectorFilter")) $("#timelineVectorFilter").value = "";
    loadTimeline();
  });
  $("#timelineSourceFilter")?.addEventListener("change", () => {
    resetPages(["timeline", "timelineMetrics"]);
    loadTimeline();
  });
  $("#timelineScaleFilter")?.addEventListener("change", () => {
    resetPages(["timeline", "timelineMetrics"]);
    loadTimeline();
  });
  $("#timelineVectorFilter")?.addEventListener("change", () => {
    resetPages(["timeline", "timelineMetrics"]);
    loadTimeline();
  });
  $("#timelineQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPages(["timeline", "timelineMetrics"]);
      loadTimeline();
    }
  });
  $("#actorDirectoryGroupFilter")?.addEventListener("change", () => {
    resetPage("actorDirectory");
    state.selectedActor = null;
    loadActorDirectory();
  });
  $("#actorDirectoryRoleFilter")?.addEventListener("change", () => {
    resetPage("actorDirectory");
    state.selectedActor = null;
    loadActorDirectory();
  });
  $("#actorDirectorySourceFilter")?.addEventListener("change", () => {
    resetPage("actorDirectory");
    state.selectedActor = null;
    loadActorDirectory();
  });
  $("#actorDirectoryQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPage("actorDirectory");
      state.selectedActor = null;
      loadActorDirectory();
    }
  });
  $("#creatorTypeFilter")?.addEventListener("change", () => {
    resetPage("creators");
    loadCreators();
  });
  $("#creatorSourceFilter")?.addEventListener("change", () => {
    resetPage("creators");
    loadCreators();
  });
  $("#creatorQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPage("creators");
      loadCreators();
    }
  });
  $("#agentHarnessQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      loadAgentsHarnesses();
      loadCapabilityBridges();
    }
  });
  $("#refreshAgents")?.addEventListener("click", refreshAgentsHarnesses);
  $("#refreshAgentVisuals")?.addEventListener("click", refreshAgentVisuals);
  $("#refreshCapabilityBridges")?.addEventListener("click", refreshCapabilityBridges);
  $("#refreshEcosystemSync")?.addEventListener("click", refreshEcosystemSync);
  $("#refreshGroupingRegistry")?.addEventListener("click", () => loadGroupingRefresh(true));
  $("#autoRunGroupingRefresh")?.addEventListener("click", autoRunGroupingRefresh);
  $("#refreshDependencies")?.addEventListener("click", refreshDependencies);
  $("#nodeCapabilityModeFilter")?.addEventListener("change", () => {
    resetPages(["nodeCapabilityTimeline", "nodeCapabilityNodes", "nodeCapabilityCaps", "nodeCapabilitySkills", "nodeCapabilityAssets"]);
    loadNodeCapabilitySkills();
  });
  $("#nodeCapabilityQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPages(["nodeCapabilityTimeline", "nodeCapabilityNodes", "nodeCapabilityCaps", "nodeCapabilitySkills", "nodeCapabilityAssets"]);
      loadNodeCapabilitySkills();
    }
  });
  $("#refreshNodeVisuals")?.addEventListener("click", refreshNodeVisuals);
  window.addEventListener("hapa:ncs-select", (event) => {
    selectNodeCapabilityItem(event.detail?.id, event.detail?.target_type);
  });
  $("#turnPlatformFilter")?.addEventListener("change", () => {
    resetPages(["turns", "turnSources"]);
    state.selectedTurn = null;
    loadTurns();
  });
  $("#turnTypeFilter")?.addEventListener("change", () => {
    resetPages(["turns", "turnSources"]);
    state.selectedTurn = null;
    loadTurns();
  });
  $("#turnQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPages(["turns", "turnSources"]);
      state.selectedTurn = null;
      loadTurns();
    }
  });
  $("#lineageQueryInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      resetPages(["wisdomCards", "lineageTurns", "lineageLearning", "lineageResults"]);
      loadLineage();
    }
  });
  $("#refreshLineage")?.addEventListener("click", refreshLineage);
  $("#refreshProductionDashboard")?.addEventListener("click", loadProductionDashboard);
  $("#refreshLoraTraining")?.addEventListener("click", loadLoraTraining);
  $("#mineLoraDataset")?.addEventListener("click", mineLoraDataset);
  $("#runLoraPipeline")?.addEventListener("click", runLoraPipeline);
  $("#dryRunLoraTraining")?.addEventListener("click", dryRunLoraTraining);
  $("#mediaQueueStatus")?.addEventListener("change", () => {
    state.mediaQueueStatus = $("#mediaQueueStatus").value;
    resetPage("mediaJobs");
    loadMediaQueue();
  });
  $("#mediaQueueType")?.addEventListener("change", () => {
    state.mediaQueueType = $("#mediaQueueType").value;
    resetPage("mediaJobs");
    loadMediaQueue();
  });
  $("#mediaQueueTarget")?.addEventListener("change", () => {
    state.mediaQueueTarget = $("#mediaQueueTarget").value;
    resetPage("mediaJobs");
    loadMediaQueue();
  });
  $("#mediaQueueQuery")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      state.mediaQueueQuery = $("#mediaQueueQuery").value;
      resetPage("mediaJobs");
      loadMediaQueue();
    }
  });
  $("#seedMediaQueue")?.addEventListener("click", seedMediaQueue);
  $("#claimMediaJob")?.addEventListener("click", claimMediaJob);
  $("#refreshMediaQueue")?.addEventListener("click", () => {
    state.mediaQueueQuery = $("#mediaQueueQuery")?.value || "";
    resetPage("mediaJobs");
    loadMediaQueue();
  });
  [
    "#exportFormat",
    "#exportLimit",
    "#exportMaxTextChars",
    "#exportFullText",
    "#exportRelations",
    "#exportChunks",
    "#exportChunkLimit",
  ].forEach((selector) => {
    const control = $(selector);
    control?.addEventListener(control.type === "checkbox" || control.tagName === "SELECT" ? "change" : "input", updateExportPanel);
  });
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => activate(tab.dataset.view));
  });
}

async function boot() {
  bind();
  const stats = await api("/api/stats");
  state.stats = stats;
  renderStats(stats);
  renderExportPanel();
  const startupTasks = [
    ["context", () => runContext(state.currentQuery)],
    ["topics", loadTopics],
    ["ecosystem-map", loadEcosystemMap],
    ["node-capability-skills", loadNodeCapabilitySkills],
    ["creation-metrics", loadCreationMetrics],
    ["taste-profile", loadTasteProfile],
    ["attribution-profile", loadAttributionProfile],
    ["agents-harnesses", loadAgentsHarnesses],
    ["capability-bridges", loadCapabilityBridges],
    ["sync-status", loadSyncStatus],
    ["grouping-refresh", loadGroupingRefresh],
    ["creators", loadCreators],
    ["timeline", loadTimeline],
    ["turns", loadTurns],
    ["lineage", loadLineage],
    ["production-dashboard", loadProductionDashboard],
    ["lora-training", loadLoraTraining],
    ["media-queue", loadMediaQueue],
    ["articles", loadArticles],
    ["protocols", loadProtocols],
  ];
  const results = await Promise.allSettled(startupTasks.map(([name, task]) => task().catch((error) => {
    error.panelName = name;
    throw error;
  })));
  const failures = results
    .filter((result) => result.status === "rejected")
    .map((failure) => ({
      panel: failure.reason?.panelName || "unknown",
      message: failure.reason?.message || String(failure.reason),
      stack: failure.reason?.stack || "",
    }));
  window.__hapaBootFailures = failures;
  if (failures.length) {
    console.warn("Some Second Brain panels did not load on first boot.", JSON.stringify(failures));
  }
  try {
    await loadActorDirectory();
  } catch (error) {
    console.warn("Actor directory did not load on first boot.", error?.message || String(error));
  }
}

boot().catch((error) => {
  $("#statsStrip").innerHTML = `<span class="status-dot"></span><span>${escapeHtml(error.message)}</span>`;
});
