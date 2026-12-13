const taskList = document.getElementById("taskList");
const taskForm = document.getElementById("taskForm");
const taskTitleInput = document.getElementById("taskTitleInput");
const usernameInput = document.getElementById("usernameInput");
const filterSelect = document.getElementById("filterSelect");
const refreshBtn = document.getElementById("refreshBtn");
const servedByEl = document.getElementById("servedBy");
const requestMetaEl = document.getElementById("requestMeta");
const errorBanner = document.getElementById("errorBanner");

let requestCount = 0;

function updateFooter(servedBy) {
  requestCount += 1;
  const host = servedBy || "unknown";
  servedByEl.textContent = host;
  servedByEl.className = `badge ${host}`;
  requestMetaEl.textContent = `Requests: ${requestCount} | Last: ${new Date().toLocaleTimeString()}`;
}

function showError(message) {
  if (!message) {
    errorBanner.classList.add("hidden");
    errorBanner.textContent = "";
    return;
  }
  errorBanner.textContent = message;
  errorBanner.classList.remove("hidden");
}

async function apiRequest(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (data.served_by) {
    updateFooter(data.served_by);
  }
  if (!res.ok) {
    throw new Error(data.error || data.detail || `HTTP ${res.status}`);
  }
  return data;
}

async function loadTasks() {
  showError("");
  const user = usernameInput.value.trim();
  const query = filterSelect.value === "mine" && user ? `?user=${encodeURIComponent(user)}` : "";

  try {
    const data = await apiRequest(`/api/tasks${query}`);
    renderTasks(data.tasks || []);
  } catch (err) {
    showError(`Backend error: ${err.message}`);
  }
}

function renderTasks(tasks) {
  taskList.innerHTML = "";
  if (tasks.length === 0) {
    taskList.innerHTML = `<li class="task-item"><span class="task-meta">No tasks found. Add one above.</span></li>`;
    return;
  }

  for (const task of tasks) {
    const li = document.createElement("li");
    li.className = "task-item";

    const info = document.createElement("div");
    info.className = "task-info";

    const title = document.createElement("span");
    title.className = `task-title ${task.status === "done" ? "done" : ""}`;
    title.textContent = task.title;

    const meta = document.createElement("span");
    meta.className = "task-meta";
    meta.textContent = `#${task.id} | user: ${task.username} | status: ${task.status} | ${task.created_at}`;

    info.append(title, meta);

    const actions = document.createElement("div");
    actions.className = "task-actions";

    const toggleBtn = document.createElement("button");
    toggleBtn.className = "btn small secondary";
    toggleBtn.textContent = task.status === "done" ? "Undo" : "Done";
    toggleBtn.onclick = async () => {
      const nextStatus = task.status === "done" ? "pending" : "done";
      await apiRequest(`/api/tasks/${task.id}`, {
        method: "PUT",
        body: JSON.stringify({ status: nextStatus }),
      });
      await loadTasks();
    };

    const editBtn = document.createElement("button");
    editBtn.className = "btn small secondary";
    editBtn.textContent = "Edit";
    editBtn.onclick = async () => {
      const updatedTitle = prompt("Edit task title:", task.title);
      if (updatedTitle && updatedTitle.trim()) {
        await apiRequest(`/api/tasks/${task.id}`, {
          method: "PUT",
          body: JSON.stringify({ title: updatedTitle.trim() }),
        });
        await loadTasks();
      }
    };

    const delBtn = document.createElement("button");
    delBtn.className = "btn small danger";
    delBtn.textContent = "Delete";
    delBtn.onclick = async () => {
      await apiRequest(`/api/tasks/${task.id}`, { method: "DELETE" });
      await loadTasks();
    };

    actions.append(toggleBtn, editBtn, delBtn);
    li.append(info, actions);
    taskList.appendChild(li);
  }
}

taskForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  const username = usernameInput.value.trim();
  const title = taskTitleInput.value.trim();
  if (!username || !title) {
    showError("Please enter both a username and a task title.");
    return;
  }

  try {
    await apiRequest("/api/tasks", {
      method: "POST",
      body: JSON.stringify({ username, title }),
    });
    taskTitleInput.value = "";
    await loadTasks();
  } catch (err) {
    showError(`Create failed: ${err.message}`);
  }
});

filterSelect.addEventListener("change", loadTasks);
refreshBtn.addEventListener("click", loadTasks);

loadTasks();
