const STATUS_LABELS = {
  pending: "Đang chờ",
  processing: "Đang xử lý",
  completed: "Hoàn thành",
  failed: "Thất bại",
};
const STAGES = ["pending", "processing", "completed"];
const ordersBody = document.querySelector("#orders-body");
const createDialog = document.querySelector("#create-dialog");
const detailDialog = document.querySelector("#detail-dialog");
const itemList = document.querySelector("#item-list");
let orders = [];
let selectedOrder = null;
let notificationConnection = null;
let toastTimer;
let searchTimer;
let currentView = "table";
let currentUser = null;
let authMode = "login";
let statsPeriod = "day";
const currentDate = new Date();
let statsMonth = `${currentDate.getFullYear()}-${String(currentDate.getMonth() + 1).padStart(2, "0")}`;
let statsYear = String(currentDate.getFullYear());
let statsYearChoice = "all";

const money = (amount) => new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND", maximumFractionDigits: 0 }).format(amount);
const dateTime = (value) => new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
const dateOnly = (value) => new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(value));

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let message = "Không thể hoàn tất yêu cầu.";
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function showToast(message, isError = false, actionLabel = "", actionCallback = null) {
  const toast = document.querySelector("#toast");
  document.querySelector("#toast-message").textContent = message;
  const action = document.querySelector("#toast-action");
  action.hidden = !actionLabel;
  action.textContent = actionLabel;
  action.onclick = actionCallback ? () => { actionCallback(); toast.classList.remove("visible"); } : null;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), actionLabel ? 7000 : 3000);
}

function renderOrders() {
  ordersBody.replaceChildren();
  for (const order of orders) {
    const row = node("tr");
    const idCell = node("td");
    const openButton = node("button", "order-link", order.id);
    openButton.type = "button";
    openButton.addEventListener("click", () => openDetails(order.id));
    idCell.append(openButton);

    const customerCell = node("td", "customer-cell");
    customerCell.append(node("strong", "", order.customer_name), node("small", "", order.customer_email));
    const dateCell = node("td", "", dateOnly(order.created_at));
    const totalCell = node("td", "", money(order.total));
    const statusCell = node("td");
    statusCell.append(node("span", `status-pill status-${order.status}`, STATUS_LABELS[order.status] || order.status));
    row.append(idCell, customerCell, dateCell, totalCell, statusCell);
    ordersBody.append(row);
  }
  document.querySelector("#empty-state").hidden = orders.length > 0;
  document.querySelector("#result-count").textContent = `${orders.length} đơn hàng`;
  document.querySelector("#last-updated").textContent = `Cập nhật ${new Intl.DateTimeFormat("vi-VN", { timeStyle: "short" }).format(new Date())}`;
}

async function loadOrders() {
  try {
    const params = new URLSearchParams();
    const search = document.querySelector("#order-search")?.value.trim();
    const status = document.querySelector("#status-filter")?.value;
    if (search) params.set("search", search);
    if (status) params.set("status", status);
    const query = params.toString();
    orders = await request(`/orders${query ? `?${query}` : ""}`);
    renderOrders();
    if (currentView === "kanban") renderKanban();
  } catch (error) {
    document.querySelector("#result-count").textContent = "Không thể tải dữ liệu đơn hàng";
    showToast(error.message, true);
  }
}

async function loadStats() {
  try {
    const stats = await request(`/orders/stats?period=${statsPeriod}`);
    document.querySelector("#stat-total").textContent = stats.total;
    document.querySelector("#stat-pending").textContent = stats.by_status.pending || 0;
    document.querySelector("#stat-completed").textContent = stats.by_status.completed || 0;
    document.querySelector("#stat-value").textContent = money(stats.total_value);
    renderStats(stats);
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderStats(stats) {
  const rows = document.querySelector("#stats-body");
  rows.replaceChildren();
  const monthFilter = document.querySelector("#stats-month-filter");
  const yearFilter = document.querySelector("#stats-year-filter");
  const monthInput = document.querySelector("#stats-month");
  const yearSelect = document.querySelector("#stats-year");
  monthFilter.hidden = statsPeriod !== "day";
  yearFilter.hidden = statsPeriod === "day";

  let periods = stats.periods;
  if (statsPeriod === "day") {
    monthInput.value = statsMonth;
    periods = periods.filter((item) => item.period.startsWith(`${statsMonth}-`));
  } else {
    const years = [...new Set(stats.periods.map((item) => item.period.slice(0, 4)))];
    if (!years.includes(String(currentDate.getFullYear()))) years.push(String(currentDate.getFullYear()));
    years.sort((left, right) => right.localeCompare(left));
    yearSelect.replaceChildren();
    if (statsPeriod === "year") yearSelect.append(new Option("Tất cả các năm", "all"));
    for (const year of years) yearSelect.append(new Option(year, year));

    if (statsPeriod === "month") {
      if (!years.includes(statsYear)) statsYear = years[0];
      yearSelect.value = statsYear;
      periods = periods.filter((item) => item.period.startsWith(`${statsYear}-`));
    } else {
      yearSelect.value = statsYearChoice;
      if (statsYearChoice !== "all") periods = periods.filter((item) => item.period === statsYearChoice);
    }
  }

  const totalOrders = periods.reduce((total, item) => total + item.orders, 0);
  const completedOrders = periods.reduce((total, item) => total + item.completed_orders, 0);
  const totalIncome = periods.reduce((total, item) => total + item.income, 0);
  document.querySelector("#analytics-total").textContent = totalOrders;
  document.querySelector("#analytics-completed").textContent = completedOrders;
  document.querySelector("#analytics-income").textContent = money(totalIncome);
  document.querySelector("#stats-empty").hidden = periods.length > 0;

  for (const period of periods) {
    const label = formatStatsPeriod(period.period);
    const row = node("tr");
    row.append(
      node("td", "", label),
      node("td", "", String(period.orders)),
      node("td", "", String(period.completed_orders)),
      node("td", "stats-income", money(period.income)),
    );
    rows.append(row);
  }
}

function formatStatsPeriod(value) {
  if (statsPeriod === "year") return value;
  const date = new Date(`${value}${statsPeriod === "month" ? "-01" : ""}T00:00:00Z`);
  const options = statsPeriod === "month"
    ? { month: "short", year: "numeric", timeZone: "UTC" }
    : { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" };
  return new Intl.DateTimeFormat("vi-VN", options).format(date);
}

function exportOrders() {
  if (!orders.length) return showToast("Không có đơn hàng để xuất.", true);
  const rows = [["Mã đơn", "Khách hàng", "Email", "Ngày tạo", "Tổng tiền", "Trạng thái"]];
  for (const order of orders) {
    rows.push([order.id, order.customer_name, order.customer_email, order.created_at, order.total, STATUS_LABELS[order.status] || order.status]);
  }
  const csv = "\ufeff" + rows.map((row) => row.map((value) => `"${String(value ?? "").replaceAll('"', '""')}"`).join(",")).join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `don-hang-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function appendTimeline(order) {
  const list = document.querySelector("#detail-timeline");
  list.replaceChildren();
  const terminalFailure = order.status === "failed";
  const activeStage = terminalFailure ? -1 : STAGES.indexOf(order.status);
  for (const [index, stage] of STAGES.entries()) {
    const entry = node("li");
    if (index < activeStage) entry.classList.add("done");
    if (index === activeStage) entry.classList.add("current");
    const marker = node("span", "timeline-marker");
    marker.setAttribute("aria-hidden", "true");
    const copy = node("div", "timeline-copy");
    copy.append(node("strong", "", STATUS_LABELS[stage]));
    const update = order.timeline.find((item) => item.status === stage);
    if (update) {
      const time = node("time", "", dateTime(update.at));
      copy.append(time);
      if (update.actor) copy.append(node("small", "timeline-actor", `${update.action === "undo" ? "Hoàn tác bởi " : "Cập nhật bởi "}${update.actor}`));
    }
    entry.append(marker, copy);
    list.append(entry);
  }
  if (terminalFailure) {
    const failed = node("li", "current");
    failed.append(node("span", "timeline-marker"));
    const copy = node("div", "timeline-copy");
    copy.append(node("strong", "", STATUS_LABELS.failed));
    const update = order.timeline.find((item) => item.status === "failed");
    if (update) {
      copy.append(node("time", "", dateTime(update.at)));
      if (update.actor) copy.append(node("small", "timeline-actor", `Cập nhật bởi ${update.actor}`));
    }
    failed.append(copy);
    list.append(failed);
  }
}

function renderDetails(order) {
  selectedOrder = order;
  document.querySelector("#detail-title").textContent = order.id;
  const status = document.querySelector("#detail-status");
  status.replaceChildren(node("span", `status-pill status-${order.status}`, STATUS_LABELS[order.status] || order.status));
  document.querySelector("#detail-customer").textContent = order.customer_name;
  document.querySelector("#detail-email").textContent = order.customer_email;
  document.querySelector("#detail-total").textContent = money(order.total);
  document.querySelector("#detail-created").textContent = dateTime(order.created_at);
  const items = document.querySelector("#detail-items");
  items.replaceChildren();
  for (const item of order.items) {
    const row = node("div", "detail-item");
    row.append(node("span", "", `${item.name} × ${item.quantity}`), node("strong", "", money(item.unit_price * item.quantity)));
    items.append(row);
  }
  appendTimeline(order);
}

async function openDetails(orderId) {
  try {
    const order = await request(`/orders/${encodeURIComponent(orderId)}`);
    renderDetails(order);
    if (!detailDialog.open) detailDialog.showModal();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function connectNotifications() {
  const indicator = document.querySelector("#stream-status");
  notificationConnection = new signalR.HubConnectionBuilder()
    .withUrl(`${window.location.protocol}//${window.location.hostname}:8001/notifications`)
    .withAutomaticReconnect()
    .build();
  notificationConnection.on("OrderUpdated", async (updated) => {
    await Promise.all([loadOrders(), loadStats()]);
    if (selectedOrder?.id === updated.id) {
      const previousStatus = selectedOrder.status;
      renderDetails(updated);
      if (previousStatus !== updated.status) showToast(`${updated.id}: ${STATUS_LABELS[updated.status] || updated.status}`);
    }
  });
  notificationConnection.onreconnecting(() => indicator.classList.add("disconnected"));
  notificationConnection.onreconnected(() => indicator.classList.remove("disconnected"));
  notificationConnection.onclose(() => indicator.classList.add("disconnected"));
  try {
    await notificationConnection.start();
    indicator.classList.remove("disconnected");
  } catch {
    indicator.classList.add("disconnected");
    setTimeout(connectNotifications, 3000);
  }
}

function addItemRow(initial = {}) {
  const row = node("div", "item-row");
  const name = node("input");
  name.name = "item_name";
  name.required = true;
  name.maxLength = 100;
  name.placeholder = "Tên sản phẩm";
  name.value = initial.name || "";
  name.setAttribute("aria-label", "Tên sản phẩm");
  const quantity = node("input");
  quantity.name = "item_quantity";
  quantity.type = "number";
  quantity.min = "1";
  quantity.max = "999";
  quantity.step = "1";
  quantity.required = true;
  quantity.value = initial.quantity || 1;
  quantity.setAttribute("aria-label", "Số lượng");
  const price = node("input");
  price.name = "item_price";
  price.type = "number";
  price.min = "0";
  price.max = "1000000000";
  price.step = "1000";
  price.required = true;
  price.value = initial.unit_price || "";
  price.placeholder = "0";
  price.setAttribute("aria-label", "Đơn giá (VND)");
  const remove = node("button", "remove-item", "×");
  remove.type = "button";
  remove.setAttribute("aria-label", "Xóa sản phẩm");
  remove.addEventListener("click", () => {
    if (itemList.children.length === 1) return showToast("Đơn hàng cần ít nhất một sản phẩm.", true);
    row.remove();
    updateFormTotal();
  });
  row.append(name, quantity, price, remove);
  row.addEventListener("input", updateFormTotal);
  itemList.append(row);
}

function updateFormTotal() {
  const total = [...itemList.querySelectorAll(".item-row")].reduce((sum, row) => {
    const quantity = Number(row.querySelector('[name="item_quantity"]').value) || 0;
    const price = Number(row.querySelector('[name="item_price"]').value) || 0;
    return sum + quantity * price;
  }, 0);
  document.querySelector("#form-total").textContent = money(total);
}

document.querySelector("#open-create")?.addEventListener("click", () => createDialog.showModal());
document.querySelector("#refresh-orders")?.addEventListener("click", () => Promise.all([loadOrders(), loadStats()]));
document.querySelector("#export-orders")?.addEventListener("click", exportOrders);
document.querySelector(".close-detail").addEventListener("click", () => detailDialog.close());
detailDialog.addEventListener("click", (event) => { if (event.target === detailDialog) detailDialog.close(); });
createDialog.addEventListener("click", (event) => { if (event.target === createDialog) createDialog.close(); });

document.querySelector("#create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const rows = [...itemList.querySelectorAll(".item-row")];
  const payload = {
    customer_name: data.get("customer_name").trim(),
    customer_email: data.get("customer_email").trim(),
    items: rows.map((row) => ({
      name: row.querySelector('[name="item_name"]').value.trim(),
      quantity: Number(row.querySelector('[name="item_quantity"]').value),
      unit_price: Number(row.querySelector('[name="item_price"]').value),
    })),
  };
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  try {
    const order = await request("/orders", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    form.reset();
    itemList.replaceChildren();
    addItemRow();
    updateFormTotal();
    createDialog.close();
    await Promise.all([loadOrders(), loadStats()]);
    showToast(`Đơn ${order.id} đã vào hàng đợi.`);
    await openDetails(order.id);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    submit.disabled = false;
  }
});

document.querySelectorAll(".close-dialog").forEach((button) => button.addEventListener("click", () => createDialog.close()));
document.querySelector("#add-item")?.addEventListener("click", () => {
  if (itemList.children.length >= 20) return showToast("Mỗi đơn hàng tối đa 20 sản phẩm.", true);
  addItemRow();
});

addItemRow();
updateFormTotal();
loadOrders();
loadStats();
connectNotifications();

document.querySelector("#order-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadOrders, 250);
});
document.querySelector("#status-filter").addEventListener("change", loadOrders);
document.querySelector("#clear-filter").addEventListener("click", () => {
  document.querySelector("#order-search").value = "";
  document.querySelector("#status-filter").value = "";
  loadOrders();
});

function renderKanban() {
  const board = document.querySelector("#kanban-board");
  board.replaceChildren();
  const statuses = ["pending", "processing", "completed", "failed"];

  for (const status of statuses) {
    const column = node("section", "kanban-column");
    column.dataset.status = status;

    const columnOrders = orders.filter((order) => order.status === status);
    const header = node("header", "kanban-column-header");
    header.append(node("strong", "", STATUS_LABELS[status]), node("span", "kanban-count", String(columnOrders.length)));
    const cards = node("div", "kanban-cards");
    cards.dataset.status = status;

    column.addEventListener("dragover", (event) => {
      event.preventDefault();
      column.classList.add("drag-over");
    });
    column.addEventListener("dragleave", () => column.classList.remove("drag-over"));
    column.addEventListener("drop", async (event) => {
      event.preventDefault();
      column.classList.remove("drag-over");
      const orderId = event.dataTransfer.getData("text/plain");
      if (!orderId) return;
      await moveOrder(orderId, status);
    });

    if (!columnOrders.length) cards.append(node("div", "kanban-empty", "Kéo thẻ vào đây"));
    for (const order of columnOrders) {
      const card = node("article", "kanban-card");
      card.draggable = true;
      card.dataset.orderId = order.id;
      card.append(node("span", "kanban-card-id", order.id), node("strong", "", order.customer_name));
      const meta = node("div", "kanban-card-meta");
      meta.append(node("span", "", dateOnly(order.created_at)), node("strong", "", money(order.total)));
      card.append(meta);
      card.addEventListener("dragstart", (event) => {
        card.classList.add("dragging");
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", order.id);
      });
      card.addEventListener("dragend", () => card.classList.remove("dragging"));
      card.addEventListener("click", () => openDetails(order.id));
      cards.append(card);
    }

    column.append(header, cards);
    board.append(column);
  }
}

async function moveOrder(orderId, status) {
  const order = orders.find((item) => item.id === orderId);
  if (!order || order.status === status) return;

  const allowedMoves = {
    pending: ["processing", "failed"],
    processing: ["completed", "failed"],
    completed: [],
    failed: [],
  };
  if (!allowedMoves[order.status].includes(status)) {
    showToast(`Không thể chuyển ${STATUS_LABELS[order.status]} sang ${STATUS_LABELS[status]}.`, true);
    renderKanban();
    return;
  }
  if (status === "failed" && !window.confirm(`Xác nhận đánh dấu đơn ${orderId} là thất bại?`)) {
    renderKanban();
    return;
  }

  try {
    await request(`/orders/${encodeURIComponent(orderId)}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    showToast(`${orderId}: ${STATUS_LABELS[status]}`, false, "Hoàn tác", () => undoOrder(orderId));
    await Promise.all([loadOrders(), loadStats()]);
  } catch (error) {
    showToast(error.message, true);
    renderKanban();
  }
}

async function undoOrder(orderId) {
  try {
    await request(`/orders/${encodeURIComponent(orderId)}/undo`, { method: "POST" });
    showToast(`Đã hoàn tác thay đổi trạng thái của ${orderId}.`);
    await Promise.all([loadOrders(), loadStats()]);
  } catch (error) {
    showToast(error.message, true);
  }
}

function activateNav(action) {
  document.querySelectorAll("[data-nav]").forEach((item) => {
    item.classList.toggle("active", item.dataset.nav === action);
  });
}

function setView(view) {
  currentView = view;
  const board = document.querySelector("#kanban-board");
  const table = document.querySelector(".table-wrap");
  const kanbanActive = view === "kanban";
  const statsActive = view === "stats";
  document.querySelector(".orders-section").hidden = statsActive;
  document.querySelector(".stats-grid").hidden = statsActive;
  document.querySelector("#analytics-section").hidden = !statsActive;
  board.hidden = !kanbanActive;
  table.hidden = kanbanActive;

  activateNav(statsActive ? "stats" : kanbanActive ? "kanban" : "orders");

  const heading = document.querySelector(".page-heading h1");
  heading.textContent = statsActive ? "Thống kê đơn hàng" : kanbanActive ? "Bảng Kanban đơn hàng" : "Danh sách đơn hàng";
  document.querySelector(".page-heading .eyebrow").textContent = statsActive ? "BÁO CÁO" : "ĐƠN HÀNG";
  document.querySelector(".heading-copy").textContent = statsActive ? "Theo dõi số đơn và thu nhập theo từng khoảng thời gian." : "Theo dõi quá trình xử lý và trạng thái mới nhất.";
  document.querySelector("#orders-title").textContent = kanbanActive ? "Bảng Kanban" : "Danh sách đơn";
  document.querySelector(".breadcrumb strong").textContent = statsActive ? "Thống kê" : kanbanActive ? "Kanban" : "Đơn hàng";
  if (kanbanActive) renderKanban();
  if (statsActive) loadStats();
}

document.querySelectorAll("[data-nav]").forEach((item) => {
  item.onclick = (event) => {
    event.preventDefault();
    const action = item.dataset.nav;
    activateNav(action);

    if (action === "orders") {
      setView("table");
    } else if (action === "kanban") {
      setView("kanban");
    } else if (action === "create") {
      createDialog.showModal();
    } else if (action === "stats") {
      setView("stats");
    } else if (action === "refresh") {
      Promise.all([loadOrders(), loadStats()]).then(() => showToast("Đã làm mới dữ liệu."));
    } else if (action === "export") {
      exportOrders();
    } else if (action === "accounts") {
      accountsDialog.showModal();
      loadAccounts();
    }
  };
});

document.querySelector("#stats-period").addEventListener("change", (event) => {
  statsPeriod = event.target.value;
  loadStats();
});
document.querySelector("#stats-month").addEventListener("change", (event) => {
  statsMonth = event.target.value;
  loadStats();
});
document.querySelector("#stats-year").addEventListener("change", (event) => {
  if (statsPeriod === "month") statsYear = event.target.value;
  else statsYearChoice = event.target.value;
  loadStats();
});

const authScreen = document.querySelector("#auth-screen");
const appShell = document.querySelector("#app-shell");
const authForm = document.querySelector("#auth-form");

function setAuthMode(mode) {
  authMode = mode;
  const register = mode === "register";
  document.querySelector("#auth-title").textContent = register ? "Tạo tài khoản quản trị" : "Đăng nhập";
  document.querySelector("#auth-copy").textContent = register ? "Tài khoản đầu tiên sẽ có quyền quản trị toàn hệ thống." : "Đăng nhập để truy cập hệ thống đơn hàng.";
  document.querySelector("#auth-submit").textContent = register ? "Tạo tài khoản" : "Đăng nhập";
  document.querySelector("#display-name-field").hidden = !register;
  document.querySelector("#auth-password").autocomplete = register ? "new-password" : "current-password";
  document.querySelector("#auth-switch").hidden = register;
}

function showApp(user) {
  currentUser = user;
  authScreen.hidden = true;
  appShell.hidden = false;
  document.querySelector("#user-name").textContent = user.display_name;
  document.querySelector("#user-role").textContent = user.role === "admin" ? "Quản trị viên" : "Nhân viên";
  document.querySelector("#user-avatar").textContent = (user.display_name || user.username).charAt(0).toUpperCase() || "U";
  document.querySelector("#delete-order").hidden = user.role !== "admin";
  document.querySelector("#accounts-nav").hidden = user.role !== "admin";
}

async function checkAuth() {
  try {
    const user = await request("/auth/me");
    showApp(user);
    await Promise.all([loadOrders(), loadStats()]);
    connectNotifications();
  } catch {
    authScreen.hidden = false;
    appShell.hidden = true;
  }
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = document.querySelector("#auth-submit");
  const errorBox = document.querySelector("#auth-error");
  const data = new FormData(authForm);
  const payload = {
    username: data.get("username").trim(),
    password: data.get("password"),
    display_name: data.get("display_name")?.trim() || "",
  };
  submit.disabled = true;
  errorBox.hidden = true;
  try {
    const user = await request(authMode === "register" ? "/auth/register" : "/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showApp(user);
    authForm.reset();
    await Promise.all([loadOrders(), loadStats()]);
    connectNotifications();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  } finally {
    submit.disabled = false;
  }
});

document.querySelector("#auth-mode-button").addEventListener("click", () => setAuthMode("register"));

document.querySelector("#logout-button").addEventListener("click", async () => {
  await request("/auth/logout", { method: "POST" });
  location.reload();
});

const passwordDialog = document.querySelector("#password-dialog");
document.querySelector("#change-password-button").addEventListener("click", () => passwordDialog.showModal());
document.querySelectorAll(".close-password").forEach((button) => button.addEventListener("click", () => passwordDialog.close()));
document.querySelector("#password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  try {
    await request("/auth/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old_password: data.get("old_password"), new_password: data.get("new_password") }),
    });
    event.currentTarget.reset();
    passwordDialog.close();
    showToast("Đã đổi mật khẩu.");
  } catch (error) {
    showToast(error.message, true);
  }
});

const accountsDialog = document.querySelector("#accounts-dialog");

async function loadAccounts() {
  try {
    const users = await request("/admin/users");
    const body = document.querySelector("#accounts-body");
    body.replaceChildren();
    document.querySelector("#accounts-empty").hidden = users.length > 0;
    for (const user of users) {
      const row = node("tr");
      const accountCell = node("td");
      accountCell.append(node("strong", "", user.username));
      const nameCell = node("td");
      const nameInput = document.createElement("input");
      nameInput.className = "account-name-input";
      nameInput.value = user.display_name;
      nameInput.maxLength = 100;
      nameCell.append(nameInput);
      const roleCell = node("td");
      const roleSelect = document.createElement("select");
      roleSelect.className = "account-role-select";
      roleSelect.innerHTML = '<option value="staff">Nhân viên</option><option value="admin">Quản trị viên</option>';
      roleSelect.value = user.role;
      roleCell.append(roleSelect);
      const actions = node("td", "account-actions");
      const saveButton = node("button", "account-action save-account", "Lưu");
      saveButton.type = "button";
      saveButton.addEventListener("click", async () => {
        try {
          await request(`/admin/users/${user.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: nameInput.value.trim(), role: roleSelect.value }) });
          showToast("Đã cập nhật tài khoản.");
          await loadAccounts();
        } catch (error) { showToast(error.message, true); }
      });
      const passwordButton = node("button", "account-action reset-account-password", "Đặt lại mật khẩu");
      passwordButton.type = "button";
      passwordButton.addEventListener("click", async () => {
        const password = window.prompt("Nhập mật khẩu mới (tối thiểu 6 ký tự):");
        if (!password) return;
        try {
          await request(`/admin/users/${user.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
          showToast("Đã đặt lại mật khẩu.");
        } catch (error) { showToast(error.message, true); }
      });
      const deleteButton = node("button", "account-action delete-account", "Xóa");
      deleteButton.type = "button";
      deleteButton.addEventListener("click", async () => {
        if (!window.confirm(`Xóa tài khoản ${user.username}?`)) return;
        try {
          await request(`/admin/users/${user.id}`, { method: "DELETE" });
          showToast("Đã xóa tài khoản.");
          await loadAccounts();
        } catch (error) { showToast(error.message, true); }
      });
      actions.append(saveButton, passwordButton, deleteButton);
      row.append(accountCell, nameCell, roleCell, actions);
      body.append(row);
    }
  } catch (error) { showToast(error.message, true); }
}

document.querySelector("#create-user-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(event.currentTarget);
  try {
    await request("/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: data.get("username").trim(),
        display_name: data.get("display_name").trim(),
        password: data.get("password"),
        role: data.get("role"),
      }),
    });
    event.currentTarget.reset();
    showToast("Đã tạo tài khoản.");
    await loadAccounts();
  } catch (error) { showToast(error.message, true); }
});

document.querySelectorAll(".close-accounts").forEach((button) => button.addEventListener("click", () => accountsDialog.close()));