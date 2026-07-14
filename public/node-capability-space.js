import * as THREE from "/vendor/three.module.js";

const canvas = document.querySelector("#nodeCapabilityCanvas");
const inspector = document.querySelector("#nodeCapabilitySpaceInspector");

const typeConfig = {
  hapa_node: { color: 0xd946ef, label: "Hapa Node" },
  node_capability: { color: 0xf59e0b, label: "Node Capability" },
  skill: { color: 0x34d399, label: "General Skill" },
};

let renderer;
let scene;
let camera;
let graphGroup;
let raycaster;
let pointer;
let pointerState = { down: false, x: 0, y: 0, startX: 0, startY: 0 };
let meshGroups = [];
let graphNodes = [];
let graphEdges = [];
let idToNode = new Map();
let animationFrame = 0;
let selectedId = "";
let latestPayload = null;
let active = false;

function compactNumber(value) {
  return new Intl.NumberFormat("en", { notation: "compact" }).format(value || 0);
}

function compactHours(value) {
  const hours = Number(value || 0);
  if (!hours) return "0h";
  if (hours < 1) return `${Math.round(hours * 60)}m`;
  return `${new Intl.NumberFormat("en", { maximumFractionDigits: hours < 10 ? 1 : 0 }).format(hours)}h`;
}

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function init() {
  if (!canvas || renderer) return;
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x050912, 240, 780);
  camera = new THREE.PerspectiveCamera(46, 1, 0.1, 1800);
  camera.position.set(0, -310, 310);
  camera.lookAt(0, 0, 0);
  graphGroup = new THREE.Group();
  scene.add(graphGroup);
  scene.add(new THREE.AmbientLight(0xdceeff, 1.2));
  const key = new THREE.PointLight(0x22d3ee, 3, 700);
  key.position.set(-150, -180, 220);
  scene.add(key);
  const fill = new THREE.PointLight(0xf59e0b, 1.8, 640);
  fill.position.set(210, 140, -120);
  scene.add(fill);
  raycaster = new THREE.Raycaster();
  pointer = new THREE.Vector2();
  bindCanvas();
  resize();
  requestRender();
}

function bindCanvas() {
  canvas.addEventListener("pointerdown", (event) => {
    pointerState = { down: true, x: event.clientX, y: event.clientY, startX: event.clientX, startY: event.clientY };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!pointerState.down) return;
    const dx = event.clientX - pointerState.x;
    const dy = event.clientY - pointerState.y;
    pointerState.x = event.clientX;
    pointerState.y = event.clientY;
    graphGroup.rotation.z += dx * 0.004;
    graphGroup.rotation.x = THREE.MathUtils.clamp(graphGroup.rotation.x + dy * 0.003, -0.95, 0.95);
    requestRender();
  });
  canvas.addEventListener("pointerup", (event) => {
    canvas.releasePointerCapture(event.pointerId);
    const moved = Math.abs(event.clientX - pointerState.startX) + Math.abs(event.clientY - pointerState.startY);
    pointerState.down = false;
    if (moved < 8) pick(event);
  });
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    camera.position.multiplyScalar(event.deltaY > 0 ? 1.08 : 0.92);
    camera.position.clampLength(120, 760);
    requestRender();
  }, { passive: false });
  window.addEventListener("resize", resize);
}

function resize() {
  if (!renderer || !canvas) return;
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, rect.width || canvas.clientWidth || 720);
  const height = Math.max(320, rect.height || canvas.clientHeight || 460);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  requestRender();
}

function clearGraph() {
  if (!graphGroup) return;
  while (graphGroup.children.length) {
    const child = graphGroup.children.pop();
    child.geometry?.dispose?.();
    if (Array.isArray(child.material)) {
      child.material.forEach((material) => material.dispose?.());
    } else {
      child.material?.dispose?.();
    }
  }
  meshGroups = [];
}

function renderGraph(payload) {
  latestPayload = payload;
  if (!active) return;
  init();
  const space = payload?.space || {};
  graphNodes = space.nodes || [];
  graphEdges = space.edges || [];
  idToNode = new Map(graphNodes.map((node) => [node.id, node]));
  clearGraph();
  addEdges();
  addNodes();
  renderInspector(idToNode.get(selectedId) || graphNodes[0], payload);
  requestRender();
}

function addEdges() {
  const positions = [];
  const colors = [];
  const color = new THREE.Color();
  for (const edge of graphEdges) {
    const source = idToNode.get(edge.source);
    const target = idToNode.get(edge.target);
    if (!source || !target) continue;
    const sourcePosition = source.position || [0, 0, 0];
    const targetPosition = target.position || [0, 0, 0];
    positions.push(sourcePosition[0], sourcePosition[1], sourcePosition[2]);
    positions.push(targetPosition[0], targetPosition[1], targetPosition[2]);
    const edgeColor = edge.relation === "capability_draws_on_skill" ? 0x34d399 : 0x22d3ee;
    color.setHex(edgeColor);
    colors.push(color.r, color.g, color.b, color.r, color.g, color.b);
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  const material = new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.34 });
  graphGroup.add(new THREE.LineSegments(geometry, material));
}

function addNodes() {
  const byType = new Map();
  for (const node of graphNodes) {
    const type = node.type || "skill";
    if (!byType.has(type)) byType.set(type, []);
    byType.get(type).push(node);
  }
  for (const [type, nodes] of byType.entries()) {
    const config = typeConfig[type] || typeConfig.skill;
    const geometry = type === "hapa_node" ? new THREE.IcosahedronGeometry(1, 2) : new THREE.SphereGeometry(1, 16, 12);
    const material = new THREE.MeshStandardMaterial({
      color: config.color,
      emissive: config.color,
      emissiveIntensity: type === "hapa_node" ? 0.28 : 0.18,
      roughness: 0.34,
      metalness: 0.32,
    });
    const mesh = new THREE.InstancedMesh(geometry, material, nodes.length);
    mesh.userData.nodes = nodes;
    const matrix = new THREE.Matrix4();
    const position = new THREE.Vector3();
    const quaternion = new THREE.Quaternion();
    const scale = new THREE.Vector3();
    nodes.forEach((node, index) => {
      const pos = node.position || [0, 0, 0];
      const size = Number(node.size || 4);
      position.set(pos[0], pos[1], pos[2]);
      scale.setScalar(size);
      matrix.compose(position, quaternion, scale);
      mesh.setMatrixAt(index, matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
    graphGroup.add(mesh);
    meshGroups.push(mesh);
  }
}

function pick(event) {
  if (!renderer || !camera) return;
  const rect = canvas.getBoundingClientRect();
  pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster.intersectObjects(meshGroups, false)[0];
  if (!hit || hit.instanceId == null) return;
  const node = hit.object.userData.nodes?.[hit.instanceId];
  if (node) {
    window.dispatchEvent(new CustomEvent("hapa:ncs-select", { detail: { id: node.id, target_type: node.type } }));
  }
}

function renderInspector(node, payload = null) {
  if (!inspector) return;
  if (!node) {
    inspector.innerHTML = "<p class=\"panel-title\">Selection</p><p class=\"muted\">No graph payload yet.</p>";
    return;
  }
  selectedId = node.id;
  const metrics = node.metrics || {};
  const config = typeConfig[node.type] || typeConfig.skill;
  const totals = payload?.counts ? `
    <div class="chips">
      <span class="chip hot">${compactNumber(payload.counts.nodes)} nodes</span>
      <span class="chip hot">${compactNumber(payload.counts.capabilities)} caps</span>
      <span class="chip">${compactNumber(payload.counts.skills)} skills</span>
    </div>
  ` : "";
  const kanban = node.kanban_url ? `
    <a class="node-capability-space-kanban" href="${escapeHtml(node.kanban_url)}" target="_blank" rel="noreferrer">
      Open Kanban board
      <span>${escapeHtml(node.kanban_project_id || "")}</span>
    </a>
  ` : "";
  inspector.innerHTML = `
    <p class="panel-title">${escapeHtml(config.label)}</p>
    <h3>${escapeHtml(node.label)}</h3>
    ${node.node_label ? `<p class="muted">${escapeHtml(node.node_label)}</p>` : ""}
    ${kanban}
    <div class="metric-grid compact">
      <div class="metric-tile"><span>Turns</span><strong>${compactNumber(metrics.turn_count)}</strong></div>
      <div class="metric-tile"><span>Words</span><strong>${compactNumber(metrics.learning_execution_words)}</strong></div>
      <div class="metric-tile"><span>Hours</span><strong>${compactHours(metrics.learning_hours)}</strong></div>
      <div class="metric-tile"><span>LOC</span><strong>${compactNumber(metrics.code_lines)}</strong></div>
    </div>
    ${totals}
    <p class="muted">${escapeHtml(node.id)}</p>
  `;
}

function requestRender() {
  if (!active || animationFrame || !renderer) return;
  animationFrame = requestAnimationFrame(() => {
    animationFrame = 0;
    renderer?.render(scene, camera);
  });
}

window.addEventListener("hapa:ncs-data", (event) => renderGraph(event.detail));
window.addEventListener("hapa:ncs-select", (event) => {
  if (!active) return;
  init();
  const node = idToNode.get(event.detail?.id);
  if (node) {
    renderInspector(node);
    requestRender();
  }
});
window.addEventListener("hapa:view-activated", (event) => {
  if (event.detail?.view === "node-capability-skills") {
    active = true;
    init();
    resize();
    if (latestPayload) renderGraph(latestPayload);
    requestRender();
  } else {
    active = false;
    if (animationFrame) {
      cancelAnimationFrame(animationFrame);
      animationFrame = 0;
    }
  }
});
