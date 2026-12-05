// Front end for the mini learning platform. Plain JS talks to the Flask JSON API.
const $ = (sel) => document.querySelector(sel);
const state = { user: null };

// Small DOM helper. Text is always inserted with textContent, never innerHTML.
function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  for (const child of [].concat(children)) {
    node.append(child instanceof Node ? child : document.createTextNode(child));
  }
  return node;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    method: options.method || "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function showMessage(text, ok = false) {
  const box = $("#message");
  box.textContent = text;
  box.className = ok ? "message ok" : "message error";
}

// ---- Auth ---------------------------------------------------------------
function renderAuth() {
  const loggedIn = Boolean(state.user);
  $("#auth").hidden = loggedIn;
  $("#user-bar").hidden = !loggedIn;
  $("#user-name").textContent = loggedIn ? `Hi, ${state.user.name}` : "";
  $("#dashboard").hidden = !loggedIn;
}

async function handleAuth(path, form) {
  const body = Object.fromEntries(new FormData(form).entries());
  try {
    state.user = await api(path, { method: "POST", body });
    form.reset();
    showMessage(path.endsWith("register") ? "Account created. Welcome!" : "Logged in.", true);
    renderAuth();
    await loadDashboard();
  } catch (err) {
    showMessage(err.message);
  }
}

// ---- Catalogue ----------------------------------------------------------
function courseCard(course) {
  const button = el("button", { type: "button" }, "Enroll");
  button.addEventListener("click", () => enroll(course.id));
  return el("article", { class: "card" }, [
    el("span", { class: "tag" }, `${course.category} · ${course.level}`),
    el("h3", {}, course.title),
    el("p", {}, course.description),
    el("p", { class: "meta" }, `${course.video_count} videos · watch all to complete`),
    button,
  ]);
}

async function loadCourses() {
  const q = $("#search").value.trim();
  try {
    const courses = await api(`/api/courses?q=${encodeURIComponent(q)}`);
    const grid = $("#courses");
    grid.replaceChildren(...courses.map(courseCard));
    if (!courses.length) grid.append(el("p", {}, "No courses match your search."));
  } catch (err) {
    showMessage(err.message);
  }
}

async function enroll(courseId) {
  if (!state.user) {
    showMessage("Log in to enroll in a course.");
    $("#auth").scrollIntoView({ behavior: "smooth" });
    return;
  }
  try {
    await api(`/api/courses/${courseId}/enroll`, { method: "POST" });
    showMessage("Enrolled! Your videos are under My learning.", true);
    await loadDashboard();
  } catch (err) {
    showMessage(err.message);
  }
}

// ---- Dashboard ----------------------------------------------------------
function videoItem(course, video) {
  const checkbox = el("input", {
    type: "checkbox",
    "aria-label": `Mark "${video.title}" as watched`,
  });
  checkbox.checked = video.watched;
  checkbox.addEventListener("change", async () => {
    try {
      const res = await api(`/api/courses/${course.id}/videos/${video.id}/watched`, {
        method: "POST",
        body: { watched: checkbox.checked },
      });
      showMessage(
        res.progress === 100 ? `Course complete: ${course.title}!` : "Progress saved.",
        true,
      );
      await loadDashboard();
    } catch (err) {
      checkbox.checked = !checkbox.checked; // revert on failure
      showMessage(err.message);
    }
  });
  return el("div", { class: "video" }, [
    el("iframe", {
      src: `https://www.youtube-nocookie.com/embed/${video.youtube_id}`,
      title: video.title,
      loading: "lazy",
      allow: "accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture",
      allowfullscreen: "",
    }),
    el("label", { class: "check" }, [
      checkbox,
      el("span", {}, `Part ${video.position}: ${video.title}`),
    ]),
  ]);
}

function courseProgress(course) {
  const fill = el("span", {});
  fill.style.width = `${course.progress}%`;
  const bar = el("div", {
    class: "bar",
    role: "progressbar",
    "aria-label": `${course.title} progress`,
    "aria-valuemin": "0",
    "aria-valuemax": "100",
    "aria-valuenow": String(course.progress),
  }, fill);
  const done = course.progress === 100;
  return el("article", { class: "course" }, [
    el("div", { class: "course-head" }, [
      el("h3", {}, course.title),
      el("span", { class: done ? "tag done" : "tag" }, done ? "Completed" : `${course.progress}%`),
    ]),
    bar,
    el("div", { class: "videos" }, course.videos.map((v) => videoItem(course, v))),
  ]);
}

async function loadDashboard() {
  if (!state.user) return;
  try {
    const data = await api("/api/dashboard");
    $("#avg").textContent = `${data.average_progress}%`;
    const list = $("#enrolled");
    if (!data.courses.length) {
      list.replaceChildren(el("p", {}, "No enrollments yet. Browse the catalogue below."));
    } else {
      list.replaceChildren(...data.courses.map(courseProgress));
    }
  } catch (err) {
    showMessage(err.message);
  }
}

// ---- Start-up -----------------------------------------------------------
document.addEventListener("DOMContentLoaded", async () => {
  $("#login-form").addEventListener("submit", (e) => { e.preventDefault(); handleAuth("/api/login", e.target); });
  $("#register-form").addEventListener("submit", (e) => { e.preventDefault(); handleAuth("/api/register", e.target); });
  $("#logout").addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    state.user = null;
    renderAuth();
    showMessage("Logged out.", true);
  });
  $("#search").addEventListener("input", loadCourses);

  try {
    state.user = await api("/api/me");
  } catch {
    state.user = null; // not logged in yet
  }
  renderAuth();
  await Promise.all([loadCourses(), loadDashboard()]);
});
