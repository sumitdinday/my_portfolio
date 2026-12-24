"use strict";
const $ = (selector) => document.querySelector(selector);
const view = $("#view");
const studentSelect = $("#student-select");
const categories = ["Engineering", "Design", "Career", "Community"];
const labels = { events: "Discover events", reservations: "My reservations", admin: "Organizer dashboard" };
const icons = { Engineering: "⌘", Design: "✧", Career: "↗", Community: "✺" };
const state = { student: 1, route: "events", query: "", category: "", availability: "all", includeCancelled: false, bookings: [], generation: 0, searchGeneration: 0 };
let toastTimer, searchTimer;

function esc(value) {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function dateLabel(value) {
  return new Date(value).toLocaleString(undefined, { weekday:"short", month:"short", day:"numeric", hour:"numeric", minute:"2-digit" });
}
function statusLabel(value) { return ({ confirmed:"Confirmed", waitlisted:"Waitlisted", cancelled:"Cancelled", open:"Seats open", waitlist:"Waitlist open", ended:"Event started", promoted:"Promoted" })[value] || value; }
function pill(value) { return '<span class="pill ' + esc(value) + '">' + esc(statusLabel(value)) + '</span>'; }
function empty(title, message) { return '<div class="empty"><h3>' + esc(title) + '</h3><p>' + esc(message) + '</p></div>'; }
async function api(path, method="GET", body) {
  const response = await fetch("/api" + path, {
    method,
    headers: body ? { "Content-Type":"application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  if (!response.ok) {
    const text = Array.isArray(data.detail) ? data.detail.map((x) => x.msg).join("; ") : data.detail;
    throw new Error(text || "Request failed. Please try again.");
  }
  return data;
}
function notify(message, error=false) {
  const toast = $("#status");
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 5000);
}
function metrics(values) {
  return '<div class="metrics">' + values.map(([icon, number, label]) => (
    '<div class="metric"><div class="metric-icon" aria-hidden="true">' + icon + '</div><div><strong>' + esc(number) + '</strong><small>' + esc(label) + '</small></div></div>'
  )).join("") + '</div>';
}
function progress(event) {
  const percentage = Math.round(100 * event.confirmed / event.capacity);
  return '<div class="progress-line"><span><strong>' + event.confirmed + '/' + event.capacity + '</strong> reserved</span><span>' + event.remaining + ' left</span></div><div role="progressbar" class="progress '+(percentage === 100 ? "full" : "")+'" aria-label="Seat utilization" aria-valuenow="' + percentage + '" aria-valuemin="0" aria-valuemax="100"><span style="width:' + percentage + '%"></span></div>';
}
function eventCard(event) {
  const booking = state.bookings.find((b) => b.event_id === event.id && b.status !== "cancelled");
  let button;
  if (booking) button = '<button class="btn secondary book" data-view="reservations">✓ ' + (booking.status === "waitlisted" ? "Waitlisted · #" + booking.queue_position : "Reserved") + '</button>';
  else if (event.availability === "ended") button = '<button class="btn secondary book" disabled>Event started</button>';
  else button = '<button class="btn '+(event.availability === "waitlist" ? "warn":"primary")+' book" data-book="' + event.id + '">' + (event.availability === "waitlist" ? "Join waitlist" : "Reserve seat") + '</button>';
  return '<article class="event-card"><div class="card-top"><div aria-hidden="true" class="event-symbol ' + esc(event.category) + '">' + (icons[event.category] || "◈") + '</div>' + pill(event.availability) + '</div><div class="card-category">' + esc(event.category) + '</div><h3>' + esc(event.title) + '</h3><p class="description">' + esc(event.description) + '</p><div class="event-meta"><span>◷ ' + esc(dateLabel(event.starts_at)) + '</span><span>⌖ ' + esc(event.venue) + '</span></div><div>' + progress(event) + '</div><div class="reservation-note">' + event.waitlisted + ' waiting</div>' + button + '</article>';
}
function showEventList(events) {
  const result = $("#event-results"), count = $("#event-count");
  if (!result || !count) return;
  count.textContent = events.length + (events.length === 1 ? " event" : " events") + " found";
  result.innerHTML = events.length ? events.map(eventCard).join("") : empty("No matching events", "Try a different search or clear the filters.");
}
async function searchEvents() {
  if (state.route !== "events") return;
  const seq = ++state.searchGeneration;
  const params = new URLSearchParams({ q:state.query, availability:state.availability });
  if (state.category) params.set("category", state.category);
  try {
    const events = await api("/events?" + params);
    if (state.route === "events" && seq === state.searchGeneration) showEventList(events);
  } catch (err) {
    if (seq === state.searchGeneration) notify(err.message, true);
  }
}
async function renderEvents(seq) {
  const [all, bookings] = await Promise.all([api("/events"), api("/reservations?student_id=" + state.student)]);
  if (seq !== state.generation) return;
  state.bookings = bookings;
  view.innerHTML = '<section class="hero"><div><div class="hero-kicker">EXPLORE · CONNECT · LEARN</div><h2>Your next big thing starts here.</h2><p>Book a seat at campus workshops, meetups and skill-building events. Full event? Join the fair, automatic waitlist.</p></div><div class="hero-mark" aria-hidden="true"><span>✧</span><span>✓</span><span>⌘</span><span>◷</span></div></section>' +
    metrics([["◈", all.filter(e=>e.availability!=="ended").length,"Upcoming events"],["✓",bookings.filter(b=>b.status==="confirmed").length,"Confirmed seats"],["◷",bookings.filter(b=>b.status==="waitlisted").length,"On waitlist"]]) +
    '<section><div class="section-title"><div><h2>Explore the calendar</h2><p>Find a workshop that fits your interests.</p></div></div><div class="filters"><label class="search-box"><span aria-hidden="true">⌕</span><input id="event-search" maxlength="100" value="' + esc(state.query) + '" placeholder="Search events, topics, venues…" aria-label="Search events"></label><label>Category<select id="category-filter" aria-label="Filter by category"><option value="">All categories</option>' + categories.map(c=>'<option value="'+c+'" '+(state.category===c?"selected":"")+'>'+c+'</option>').join("") + '</select></label><label>Availability<select id="availability-filter" aria-label="Filter by availability">' + [["all","All availability"],["open","Seats open"],["waitlist","Waitlist open"],["ended","Event started"]].map(([v,l])=>'<option value="'+v+'" '+(state.availability===v?"selected":"")+'>'+l+'</option>').join("") + '</select></label></div><div class="result-count" id="event-count"></div><div id="event-results" class="event-grid"></div></section>';
  if (!state.query && !state.category && state.availability === "all") showEventList(all);
  else await searchEvents();
}
async function renderReservations(seq) {
  const bookings = await api("/reservations?student_id="+state.student+"&include_cancelled="+state.includeCancelled);
  if (seq !== state.generation) return;
  state.bookings = bookings;
  const rows = bookings.map(b=>{
    const note = b.status === "waitlisted" ? "Queue position #" + b.queue_position + " · automatically promoted when a seat opens" : (b.status === "confirmed" ? "Your place is secured. No payment needed in this demo." : "Reservation was cancelled.");
    const canCancel = b.status !== "cancelled" && new Date(b.starts_at) > new Date();
    return '<article class="reservation"><div>' + pill(b.status) + '<h3>' + esc(b.title) + '</h3><div class="event-meta"><span>◷ ' + esc(dateLabel(b.starts_at)) + '</span><span>⌖ ' + esc(b.venue) + '</span></div><div class="reservation-note">' + esc(note) + '</div></div>' + (canCancel?'<button class="btn danger" data-cancel="'+b.id+'">Cancel reservation</button>':"") + '</article>';
  }).join("");
  view.innerHTML = '<div class="section-title"><div><h2>Your bookings</h2><p>Manage confirmed seats and track your queue position.</p></div><label class="checkbox"><input id="show-cancelled" type="checkbox" '+(state.includeCancelled?"checked":"")+'> Show cancelled</label></div><div class="reservation-list">'+(rows || empty("No reservations yet","Discover an event to secure a seat or join a waitlist."))+'</div>';
}
async function renderAdmin(seq) {
  const data = await api("/admin/overview");
  if (seq !== state.generation) return;
  const events = data.events.map(e=>'<tr><td>'+esc(e.title)+'<div class="reservation-note">'+esc(e.category)+'</div></td><td>'+e.confirmed+'/'+e.capacity+'</td><td>'+e.waitlisted+'</td><td><div class="progress"><span style="width:'+Math.round(100*e.confirmed/e.capacity)+'%"></span></div></td></tr>').join("");
  const activity = data.audit.map(a=>'<li>'+pill(a.action)+'<div><strong>'+esc(a.title)+'</strong><small>'+esc(a.student_name)+' · '+esc(dateLabel(a.created_at))+'</small></div></li>').join("");
  const defaultStart = new Date(Date.now() + 86400000);
  const localDate = new Date(defaultStart.getTime() - defaultStart.getTimezoneOffset()*60000).toISOString().slice(0,16);
  view.innerHTML = '<div class="section-title"><div><h2>Capacity overview</h2><p>Demo organizer view: inspect live reservations, create synthetic events and see audit history.</p></div></div>'+
    metrics([["◈",data.totals.upcoming_events,"Upcoming events"],["✓",data.totals.confirmed+" / "+data.totals.capacity,"Seats reserved"],["◷",data.totals.waitlisted,"Waitlisted students"]])+
    '<div class="organizer-layout"><section class="panel"><h3>Event utilization</h3><div class="table-scroll"><table><thead><tr><th>Event</th><th>Occupancy</th><th>Queue</th><th>Utilization</th></tr></thead><tbody>'+events+'</tbody></table></div><p style="margin:15px 0 0">'+data.totals.cancelled+' cancelled reservations in audit history.</p></section>'+
    '<section class="panel"><h3>Create a demo event</h3><p>Dates use your browser’s timezone. Bookings begin with empty seats.</p><form id="event-form" class="form-grid"><label class="full-row">Event title<input name="title" minlength="3" maxlength="100" required placeholder="e.g. Python study group"></label><label>Category<select name="category">'+categories.map(c=>'<option>'+c+'</option>').join("")+'</select></label><label>Capacity<input name="capacity" type="number" min="1" max="1000" value="10" required></label><label class="full-row">Venue<input name="venue" minlength="2" maxlength="100" required placeholder="e.g. Lab B"></label><label class="full-row">Start time<input name="starts_at" type="datetime-local" min="'+localDate.slice(0,10)+'T00:00" value="'+localDate+'" required></label><label class="full-row">Description<textarea name="description" minlength="10" maxlength="500" rows="3" required placeholder="What will participants learn?"></textarea></label><button class="btn primary full-row" type="submit">Create event</button></form></section>'+
    '<section class="panel"><h3>Recent activity</h3><ul class="audit-list">'+activity+'</ul></section></div>';
  // Allow events later today; browser validation compares local date-time.
  $("#event-form").elements.starts_at.min = new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16);
}
async function render(route=state.route) {
  state.route = labels[route] ? route : "events";
  const seq = ++state.generation;
  ++state.searchGeneration;
  clearTimeout(searchTimer);
  $("#page-title").textContent = labels[state.route];
  document.querySelectorAll(".nav-item").forEach(b=>{
    const active = b.dataset.view === state.route;
    b.classList.toggle("active", active);
    if(active) b.setAttribute("aria-current","page"); else b.removeAttribute("aria-current");
  });
  view.innerHTML = '<div class="loading">Loading…</div>';
  try {
    if (state.route === "events") await renderEvents(seq);
    else if (state.route === "reservations") await renderReservations(seq);
    else await renderAdmin(seq);
  } catch (err) {
    if (seq === state.generation) view.innerHTML = empty("Something went wrong", err.message);
  }
}
function changeRoute(route) {
  if(route===state.route){ render(route); return; }
  history.pushState(null,"","#"+route); render(route);
}
document.addEventListener("click", async (event)=>{
  const btn = event.target.closest("button[data-view],button[data-book],button[data-cancel]");
  if (!btn || btn.disabled) return;
  if (btn.dataset.view) { changeRoute(btn.dataset.view); return; }
  const owner = state.student;
  btn.disabled = true;
  try {
    if(btn.dataset.book){
      const out = await api("/reservations","POST",{ event_id:Number(btn.dataset.book),student_id:owner });
      const reservation = out.reservation;
      notify(reservation.status === "confirmed" ? "Seat confirmed!" : "Added to waitlist · position #" + reservation.queue_position);
    } else if(btn.dataset.cancel) {
      const out = await api("/reservations/"+Number(btn.dataset.cancel)+"/cancel","POST",{ student_id:owner });
      notify(out.promoted?"Cancelled. The next student was automatically promoted.":"Reservation cancelled.");
    }
    await render();
  } catch(err){ notify(err.message,true); btn.disabled=false; }
});
document.addEventListener("input",(e)=>{
  if(e.target.id==="event-search") {
    state.query=e.target.value;
    clearTimeout(searchTimer);
    ++state.searchGeneration;
    searchTimer=setTimeout(searchEvents,180);
  }
});
document.addEventListener("change",(e)=>{
  if(e.target.id==="student-select"){ state.student=Number(e.target.value); localStorage.setItem("campusslot_student",String(state.student)); render(); }
  if(e.target.id==="category-filter"){ state.category=e.target.value; searchEvents(); }
  if(e.target.id==="availability-filter"){ state.availability=e.target.value; searchEvents(); }
  if(e.target.id==="show-cancelled"){ state.includeCancelled=e.target.checked; render(); }
});
document.addEventListener("submit", async(e)=>{
  if(e.target.id!=="event-form")return;
  e.preventDefault();
  const form=e.target, button=form.querySelector("button[type=submit]");
  if(!form.reportValidity())return;
  button.disabled=true;
  try {
    const values=Object.fromEntries(new FormData(form));
    values.capacity=Number(values.capacity);
    values.starts_at=new Date(values.starts_at).toISOString();
    await api("/admin/events","POST",values);
    notify("Demo event created."); await render("admin");
  } catch(err) { notify(err.message,true); button.disabled=false; }
});
window.addEventListener("popstate",()=>render(location.hash.slice(1)));
window.addEventListener("hashchange",()=>{const route=location.hash.slice(1);if(route!==state.route)render(route);});
(async()=>{
  try {
    const students=await api("/students");
    const preferred=Number(localStorage.getItem("campusslot_student"));
    state.student=students.some(s=>s.id===preferred)?preferred:students[0].id;
    studentSelect.innerHTML=students.map(s=>'<option value="'+s.id+'" '+(s.id===state.student?"selected":"")+'>'+esc(s.name)+'</option>').join("");
    render(location.hash.slice(1)||"events");
  } catch(err){view.innerHTML=empty("CampusSlot unavailable",err.message);}
})();
