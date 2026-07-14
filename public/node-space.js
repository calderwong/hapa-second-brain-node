import * as THREE from "/vendor/three.module.js";

const canvas = document.querySelector("#nodeSpaceCanvas");
const meta = document.querySelector("#nodeSpaceMeta");
const selection = document.querySelector("#nodeSpaceSelection");
const activityList = document.querySelector("#nodeSpaceActivityList");
const legend = document.querySelector("#nodeSpaceLegend");
const refreshButton = document.querySelector("#nodeSpaceRefresh");
const modeSelect = document.querySelector("#nodeSpaceMode");
const liveToggle = document.querySelector("#nodeSpaceLive");

const typeColors = {
  system: 0xe5edf8,
  agent: 0x22d3ee,
  harness: 0x38bdf8,
  skill: 0x34d399,
  node_skill: 0xf59e0b,
  hapa_node: 0xd946ef,
  card: 0xfb7185,
  content: 0xa78bfa,
  knowledge_body: 0x14b8a6,
  wiki_article: 0xfacc15,
};

let renderer;
let scene;
let camera;
let spaceGroup;
let nodeMesh;
let edgeLines;
let pulseGroup;
let raycaster;
let pointer;
let nodeData = [];
let edgeData = [];
let activityData = [];
let scopeData = [];
let idToNode = new Map();
let selectedNode = null;
let animationFrame = 0;
let pollTimer = 0;
let pointerState = { down: false, x: 0, y: 0, startX: 0, startY: 0 };
let scopeOverlay;
let active = false;

function compactNumber(value) {
  return new Intl.NumberFormat("en", { notation: "compact" }).format(value || 0);
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function shortText(value, chars = 110) {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  return text.length > chars ? `${text.slice(0, chars - 3)}...` : text;
}

function colorHex(type) {
  return typeColors[type] || 0x7dd3fc;
}

function modeIncludes(type) {
  const mode = modeSelect?.value || "activity";
  if (mode === "agents") return ["agent", "harness", "skill", "node_skill", "system"].includes(type);
  if (mode === "nodes") return ["hapa_node", "node_skill", "skill", "system"].includes(type);
  if (mode === "cards") return ["card", "node_skill", "hapa_node", "content", "system"].includes(type);
  return true;
}

function ensureScene() {
  if (!canvas || renderer) return;
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x020617, 0.0022);

  camera = new THREE.PerspectiveCamera(54, 1, 0.1, 1400);
  camera.position.set(0, -420, 238);
  camera.lookAt(0, 0, 0);

  spaceGroup = new THREE.Group();
  scene.add(spaceGroup);
  pulseGroup = new THREE.Group();
  scene.add(pulseGroup);

  const ambient = new THREE.AmbientLight(0x88ccff, 1.2);
  scene.add(ambient);
  const key = new THREE.PointLight(0x22d3ee, 2.2, 900);
  key.position.set(140, -220, 260);
  scene.add(key);
  const fill = new THREE.PointLight(0xd946ef, 1.4, 760);
  fill.position.set(-240, 180, -120);
  scene.add(fill);

  const grid = new THREE.GridHelper(560, 28, 0x164e63, 0x1e293b);
  grid.rotation.x = Math.PI / 2;
  grid.material.transparent = true;
  grid.material.opacity = 0.18;
  scene.add(grid);

  raycaster = new THREE.Raycaster();
  pointer = new THREE.Vector2();
  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("pointerleave", onPointerUp);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  window.addEventListener("resize", resize);
  resize();
}

function ensureScopeOverlay() {
  if (scopeOverlay || !canvas) return scopeOverlay;
  const shell = canvas.closest(".node-space-shell");
  if (!shell) return null;
  scopeOverlay = document.createElement("div");
  scopeOverlay.className = "node-space-scope-map";
  scopeOverlay.setAttribute("aria-label", "Node Space inventory scope counts");
  shell.appendChild(scopeOverlay);
  return scopeOverlay;
}

function resize() {
  if (!renderer) return;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, Math.floor(rect.width));
  const height = Math.max(360, Math.floor(rect.height));
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

function clearGroup(group) {
  while (group.children.length) {
    const child = group.children.pop();
    child.geometry?.dispose?.();
    child.material?.dispose?.();
  }
}

function renderNodeSpace(data) {
  ensureScene();
  nodeData = data.nodes || [];
  edgeData = data.edges || [];
  activityData = data.activity || [];
  scopeData = data.scope_shape || [];
  idToNode = new Map(nodeData.map((node, index) => [node.id, { ...node, index }]));
  clearGroup(spaceGroup);
  clearGroup(pulseGroup);

  const nodeGeometry = new THREE.IcosahedronGeometry(1, 2);
  const nodeMaterial = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    roughness: 0.44,
    metalness: 0.22,
    emissive: 0x07111f,
    emissiveIntensity: 0.75,
  });
  nodeMesh = new THREE.InstancedMesh(nodeGeometry, nodeMaterial, Math.max(1, nodeData.length));
  nodeMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  nodeMesh.userData.kind = "nodes";
  const dummy = new THREE.Object3D();
  nodeData.forEach((node, index) => {
    const [x, y, z] = node.position || [0, 0, 0];
    const pulse = recentActivityFor(node.id);
    const inMode = modeIncludes(node.type);
    const touched = Boolean(node.agent_touched || node.metadata?.agent_touched);
    const touchScale = touched ? 1.16 + Math.min(0.34, Number(node.touch_count || 0) * 0.035) : 1;
    const scale = Number(node.size || 5) * (inMode ? 1 : 0.62) * (1 + pulse * 0.35) * touchScale;
    dummy.position.set(x, y, z);
    dummy.scale.setScalar(scale);
    dummy.updateMatrix();
    nodeMesh.setMatrixAt(index, dummy.matrix);
    const color = new THREE.Color(colorHex(node.type));
    if (pulse > 0) color.lerp(new THREE.Color(0xffffff), Math.min(0.45, pulse * 0.4));
    if (touched) color.lerp(new THREE.Color(0xfef3c7), 0.22);
    if (!inMode) color.lerp(new THREE.Color(0x020617), 0.72);
    nodeMesh.setColorAt(index, color);
  });
  nodeMesh.instanceColor.needsUpdate = true;
  spaceGroup.add(nodeMesh);

  const linePositions = [];
  const lineColors = [];
  edgeData.forEach((edge) => {
    const source = idToNode.get(edge.source);
    const target = idToNode.get(edge.target);
    if (!source || !target) return;
    const a = source.position || [0, 0, 0];
    const b = target.position || [0, 0, 0];
    linePositions.push(a[0], a[1], a[2], b[0], b[1], b[2]);
    const color = new THREE.Color(edge.activity > 0.5 ? 0xffffff : colorHex(target.type));
    const dim = 0.28 + Math.min(0.62, Number(edge.weight || 0) * 0.5 + Number(edge.activity || 0) * 0.4);
    lineColors.push(color.r * dim, color.g * dim, color.b * dim, color.r * dim, color.g * dim, color.b * dim);
  });
  const lineGeometry = new THREE.BufferGeometry();
  lineGeometry.setAttribute("position", new THREE.Float32BufferAttribute(linePositions, 3));
  lineGeometry.setAttribute("color", new THREE.Float32BufferAttribute(lineColors, 3));
  edgeLines = new THREE.LineSegments(lineGeometry, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.56 }));
  spaceGroup.add(edgeLines);

  makePulses();
  renderHud(data);
  renderScopeOverlay(data);
  renderSelection(selectedNode && idToNode.has(selectedNode.id) ? idToNode.get(selectedNode.id) : nodeData[0]);
}

function recentActivityFor(id) {
  const hit = activityData.find((event) => event.target_id === id);
  if (hit) return Math.max(0.18, Math.min(1, Number(hit.intensity || 0.45)));
  const node = idToNode.get(id);
  return node?.agent_touched ? Math.max(0.18, Math.min(0.82, Number(node.activity_intensity || 0.38))) : 0;
}

function makePulses() {
  const pulseGeometry = new THREE.SphereGeometry(3.2, 16, 10);
  const material = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85 });
  const activeEdges = edgeData
    .filter((edge) => Number(edge.activity || 0) > 0.35 && idToNode.has(edge.source) && idToNode.has(edge.target))
    .slice(0, 72);
  activeEdges.forEach((edge, index) => {
    const pulse = new THREE.Mesh(pulseGeometry, material.clone());
    pulse.material.color.setHex(index % 3 === 0 ? 0x22d3ee : index % 3 === 1 ? 0xd946ef : 0x34d399);
    pulse.userData.edge = edge;
    pulse.userData.offset = index / Math.max(1, activeEdges.length);
    pulseGroup.add(pulse);
  });
}

function renderHud(data) {
  const counts = data.counts || {};
  if (meta) {
    const inventory = counts.inventory_totals || {};
    const renderedByType = counts.rendered_by_type || {};
    const candidateByType = counts.candidate_by_type || counts.by_type || {};
    const renderedNodes = counts.rendered_nodes ?? counts.nodes ?? nodeData.length;
    const loadedNodes = counts.loaded_graph_nodes ?? counts.candidate_nodes ?? renderedNodes;
    const renderedEdges = counts.rendered_edges ?? counts.edges ?? edgeData.length;
    const candidateEdges = counts.candidate_edges ?? counts.renderable_edges ?? renderedEdges;
    const renderedHapaNodes = renderedByType.hapa_node ?? candidateByType.hapa_node ?? counts.hapa_nodes ?? 0;
    const totalHapaNodes = inventory.hapa_nodes ?? candidateByType.hapa_node ?? counts.hapa_nodes ?? 0;
    const renderedNodeSkills = renderedByType.node_skill ?? candidateByType.node_skill ?? counts.node_skills ?? 0;
    const totalNodeSkills = inventory.hapa_node_skills ?? candidateByType.node_skill ?? counts.node_skills ?? 0;
    meta.title = [
      `Rendered graph nodes: ${renderedNodes} of ${loadedNodes} loaded candidates`,
      `Rendered graph edges: ${renderedEdges} of ${candidateEdges} candidate edges`,
      `Datastore inventory: ${inventory.content_items || 0} content items, ${inventory.ai_chat_turns || 0} AI turns, ${inventory.hapa_nodes || 0} Hapa nodes`,
    ].join(" | ");
    meta.innerHTML = `
      <span class="chip hot" title="Rendered nodes / loaded graph candidates">${compactNumber(renderedNodes)} shown / ${compactNumber(loadedNodes)} loaded nodes</span>
      <span class="chip" title="Rendered edges / candidate graph edges">${compactNumber(renderedEdges)} shown / ${compactNumber(candidateEdges)} candidate edges</span>
      <span class="chip" title="Rendered Hapa nodes / total Hapa nodes in the datastore">${compactNumber(renderedHapaNodes)} shown / ${compactNumber(totalHapaNodes)} Hapa nodes</span>
      <span class="chip" title="Rendered Hapa node skills / total Hapa node skills in the datastore">${compactNumber(renderedNodeSkills)} shown / ${compactNumber(totalNodeSkills)} node skills</span>
      <span class="chip" title="Total records in the backing database">${compactNumber(inventory.content_items)} content · ${compactNumber(inventory.ai_chat_turns)} turns</span>
      <span class="chip">${compactNumber(counts.rendered_activity ?? counts.activity)} pulses</span>
    `;
  }
  if (legend) {
    legend.innerHTML = Object.entries(typeColors).map(([type, color]) =>
      `<span class="legend-swatch" style="--swatch:#${color.toString(16).padStart(6, "0")}">${escapeHtml(type.replace("_", " "))}</span>`
    ).join("");
  }
  if (activityList) {
    activityList.innerHTML = activityData.slice(0, 12).map((event) => `
      <div class="node-space-activity">
        <strong>${escapeHtml(event.agent_name || "agent")} · ${escapeHtml(event.event_type || "activity")}</strong>
        <span class="muted">${escapeHtml(shortText(event.resolved_target_label || event.target_label || event.target_id, 74))}</span>
      </div>
    `).join("") || `<p class="muted">No activity pulses yet.</p>`;
  }
}

function renderScopeOverlay(data) {
  const overlay = ensureScopeOverlay();
  if (!overlay) return;
  const buckets = (data.scope_shape || scopeData || []).filter((bucket) => Number(bucket.total || 0) > 0).slice(0, 18);
  overlay.innerHTML = buckets.map((bucket) => {
    const edge = bucket.edge || {};
    const touched = Number(bucket.recent_touched || 0);
    const scale = Math.max(0.76, Math.min(1.42, Number(bucket.scale || 1)));
    const title = [
      `${bucket.label}: ${bucket.total || 0} total`,
      `${bucket.rendered || 0} rendered`,
      `${bucket.loaded || 0} loaded`,
      `${touched} recently touched targets`,
    ].join(" | ");
    return `
      <div class="node-space-scope-anchor ${touched ? "touched" : ""}" style="--x:${Number(edge.x || 50)}%; --y:${Number(edge.y || 50)}%; --accent:${escapeHtml(bucket.color || "#7dd3fc")}; --scale:${scale}" title="${escapeHtml(title)}">
        <span>${escapeHtml(bucket.label || bucket.id)}</span>
        <strong>${compactNumber(bucket.total)}</strong>
        <small>${compactNumber(bucket.rendered)} shown · ${compactNumber(touched)} touched</small>
      </div>
    `;
  }).join("");
}

function renderSelection(node) {
  if (!selection || !node) return;
  selectedNode = node;
  const hiddenMetaKeys = new Set([
    "agent_touched",
    "activity_intensity",
    "last_touched_at",
    "recent_agents",
    "recent_event_types",
    "render_priority",
    "touch_count",
  ]);
  const metaPairs = Object.entries(node.metadata || {}).filter(([key]) => !hiddenMetaKeys.has(key)).slice(0, 5);
  const touchCount = Number(node.touch_count || node.metadata?.touch_count || 0);
  const touchLine = node.agent_touched || node.metadata?.agent_touched ? `
    <div class="node-touch-readout">
      <strong>recent agent touch</strong>
      <span>${escapeHtml(node.recent_agents || node.metadata?.recent_agents || "agent")} · ${compactNumber(touchCount || 1)} event${touchCount === 1 ? "" : "s"}</span>
      ${node.last_touched_at || node.metadata?.last_touched_at ? `<span>${escapeHtml(node.last_touched_at || node.metadata?.last_touched_at)}</span>` : ""}
    </div>
  ` : "";
  selection.innerHTML = `
    <div class="chips">
      <span class="chip hot">${escapeHtml(node.type || "node")}</span>
      <span class="chip">score ${Number(node.score || 0).toFixed(1)}</span>
      ${node.agent_touched || node.metadata?.agent_touched ? `<span class="chip">agent touched</span>` : ""}
    </div>
    <h3>${escapeHtml(node.label || node.id)}</h3>
    <p class="muted">${escapeHtml(node.id || "")}</p>
    ${touchLine}
    ${metaPairs.map(([key, value]) => `<p class="row-desc"><strong>${escapeHtml(key)}</strong>: ${escapeHtml(shortText(value, 90))}</p>`).join("")}
  `;
}

function onPointerDown(event) {
  pointerState = { down: true, x: event.clientX, y: event.clientY, startX: event.clientX, startY: event.clientY };
}

function onPointerMove(event) {
  if (!pointerState.down) return;
  const dx = event.clientX - pointerState.x;
  const dy = event.clientY - pointerState.y;
  pointerState.x = event.clientX;
  pointerState.y = event.clientY;
  spaceGroup.rotation.z += dx * 0.0022;
  spaceGroup.rotation.x += dy * 0.0018;
}

function onPointerUp(event) {
  if (!pointerState.down) return;
  const moved = Math.abs(event.clientX - pointerState.startX) + Math.abs(event.clientY - pointerState.startY);
  pointerState.down = false;
  if (moved > 3 || !nodeMesh) return;
  const rect = canvas.getBoundingClientRect();
  pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObject(nodeMesh)[0];
  if (hit && Number.isInteger(hit.instanceId)) {
    renderSelection(nodeData[hit.instanceId]);
  }
}

function onWheel(event) {
  event.preventDefault();
  const nextY = camera.position.y + event.deltaY * 0.42;
  camera.position.y = Math.max(-760, Math.min(-220, nextY));
  camera.lookAt(0, 0, 0);
}

function updatePulses(time) {
  pulseGroup.children.forEach((pulse) => {
    const edge = pulse.userData.edge;
    const source = idToNode.get(edge.source);
    const target = idToNode.get(edge.target);
    if (!source || !target) return;
    const a = new THREE.Vector3(...source.position);
    const b = new THREE.Vector3(...target.position);
    const t = (time * 0.00025 + pulse.userData.offset) % 1;
    pulse.position.lerpVectors(a, b, t);
    const scale = 0.8 + Math.sin((t + pulse.userData.offset) * Math.PI) * 0.75;
    pulse.scale.setScalar(scale);
  });
}

function animate(time = 0) {
  if (!active) {
    animationFrame = 0;
    return;
  }
  animationFrame = requestAnimationFrame(animate);
  if (!renderer) return;
  if (!pointerState.down) {
    spaceGroup.rotation.z += 0.0008;
  }
  updatePulses(time);
  renderer.render(scene, camera);
}

function startAnimation() {
  if (animationFrame) return;
  animationFrame = requestAnimationFrame(animate);
}

function stopAnimation() {
  active = false;
  if (animationFrame) {
    cancelAnimationFrame(animationFrame);
    animationFrame = 0;
  }
}

async function loadNodeSpace() {
  ensureScene();
  const data = await fetch("/api/node-space?limit=260&activity_limit=140").then((res) => {
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    return res.json();
  });
  renderNodeSpace(data);
}

function activateNodeSpace() {
  active = true;
  ensureScene();
  resize();
  startAnimation();
  if (!nodeData.length) loadNodeSpace().catch(showError);
  if (!pollTimer) {
    pollTimer = window.setInterval(() => {
      if (liveToggle?.checked && document.querySelector("#view-node-space.active")) {
        loadNodeSpace().catch(showError);
      }
    }, 8000);
  }
}

function showError(error) {
  if (meta) meta.innerHTML = `<span class="chip hot">${escapeHtml(error.message || String(error))}</span>`;
}

refreshButton?.addEventListener("click", () => loadNodeSpace().catch(showError));
modeSelect?.addEventListener("change", () => loadNodeSpace().catch(showError));
window.addEventListener("hapa:view-activated", (event) => {
  if (event.detail?.view === "node-space") {
    activateNodeSpace();
  } else {
    stopAnimation();
  }
});
window.addEventListener("hapa:context-query", () => {
  if (document.querySelector("#view-node-space.active")) {
    window.setTimeout(() => loadNodeSpace().catch(showError), 700);
  }
});

window.HapaNodeSpace = {
  activate: activateNodeSpace,
  refresh: loadNodeSpace,
  stop() {
    stopAnimation();
    if (pollTimer) window.clearInterval(pollTimer);
  },
};
