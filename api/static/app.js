const $ = (id)=>document.getElementById(id);
const j = (x)=>JSON.stringify(x,null,2);

function qs(sel){return document.querySelector(sel)}
function qsa(sel){return Array.from(document.querySelectorAll(sel))}

async function getJSON(url){ const r=await fetch(url,{cache:"no-store"}); return await r.json(); }
async function postJSON(url, body){ const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body: body?JSON.stringify(body):null}); return await r.json(); }
async function patchJSON(url, body){ const r=await fetch(url,{method:"PATCH",headers:{"Content-Type":"application/json"},body: JSON.stringify(body)}); return await r.json(); }

function switchTab(name){
  qsa(".tab").forEach(b=>b.classList.toggle("on", b.dataset.tab===name));
  qsa(".view").forEach(v=>v.classList.toggle("hidden", v.id!==`view-${name}`));
}

qsa(".tab").forEach(b=>b.addEventListener("click", ()=>switchTab(b.dataset.tab)));

let logES=null;
function appendLog(line){
  const box=$("logBox");
  box.textContent += line + "\n";
  box.scrollTop = box.scrollHeight;
}

async function refreshOverview(){
  try{
    const [health, metrics, runs, notis, dashboard, resources] = await Promise.all([
      getJSON("/api/health"),
      getJSON("/api/metrics"),
      getJSON("/api/runs?limit=5"),
      getJSON("/api/notifications?limit=5"),
      getJSON("/api/stats/dashboard"),
      getJSON("/api/system/resources")
    ]);

  $("clock").textContent = "UTC " + (health.time_utc || "--");
  $("stDb").textContent = health.db?.ok ? "Connected" : ("Error");
  $("stDb").style.color = health.db?.ok ? "var(--good)" : "var(--bad)";

  $("stLm").textContent = health.lm_studio?.ok ? "OK" : "FAIL";
  $("stLm").style.color = health.lm_studio?.ok ? "var(--good)" : "var(--bad)";

  $("stRss").textContent = health.rss?.ok ? "OK" : "FAIL";
  $("stRss").style.color = health.rss?.ok ? "var(--good)" : "var(--bad)";

  $("stArticles").textContent = metrics.articles_total ?? "--";
  $("stEvents").textContent = metrics.events_total ?? "--";
  $("stUnread").textContent = metrics.unread_notifications ?? "--";

  // System Resources
  if(resources && !resources.error) {
    // CPU
    const cpuPct = resources.cpu?.percent ?? 0;
    $("cpuText").textContent = `${cpuPct}%`;
    const cpuBar = $("cpuBar");
    cpuBar.style.width = cpuPct + '%';
    cpuBar.className = `bar ${resources.cpu?.status || 'good'}`;
    
    // Memory
    const memPct = resources.memory?.percent ?? 0;
    const memUsed = resources.memory?.used_gb ?? 0;
    const memTotal = resources.memory?.total_gb ?? 0;
    $("memText").textContent = `${memPct}% (${memUsed}/${memTotal} GB)`;
    const memBar = $("memBar");
    memBar.style.width = memPct + '%';
    memBar.className = `bar ${resources.memory?.status || 'good'}`;
    
    // Temperature
    const tempVal = resources.temperature?.celsius;
    $("tempText").textContent = tempVal ? `${tempVal} °C` : 'N/A';
    $("tempText").style.color = 
      tempVal === null ? 'var(--muted)' :
      tempVal < 60 ? 'var(--good)' :
      tempVal < 80 ? 'var(--warn)' :
      'var(--bad)';
    
    // Disk
    const diskPct = resources.disk?.percent ?? 0;
    const diskUsed = resources.disk?.used_gb ?? 0;
    const diskTotal = resources.disk?.total_gb ?? 0;
    $("diskText").textContent = `${diskPct}% (${diskUsed}/${diskTotal} GB)`;
    const diskBar = $("diskBar");
    diskBar.style.width = diskPct + '%';
    diskBar.className = `bar ${resources.disk?.status || 'good'}`;
  }

  // Quick Stats
  $("stSuccessRate").textContent = `${dashboard.success_rate_pct}%`;
  $("stAvgDuration").textContent = `${dashboard.avg_duration_sec}s`;
  $("stTodayEvents").textContent = dashboard.today_new_events;
  $("stQueueDepth").textContent = dashboard.queue_depth;
  $("stAlertsToday").textContent = `${dashboard.today_alerts_sent}/${dashboard.daily_cap}`;
  
  // Color alert cap
  const alertRatio = dashboard.today_alerts_sent / dashboard.daily_cap;
  const capColor = alertRatio > 0.8 ? "var(--warn)" : alertRatio > 1.0 ? "var(--bad)" : "var(--good)";
  $("stAlertCap").style.color = capColor;

  // Sources Health
  const srcHtml = dashboard.sources.map(s => {
    const icon = s.status === 'ok' ? '✅' : s.status === 'error' ? '❌' : '⚠️';
    return `<div class="sourceCard">
      <div class="name">${s.name}</div>
      <span class="status ${s.status}">${icon} ${s.status}</span>
      <div class="meta">${s.enabled ? 'enabled' : 'disabled'} | ${s.minutes_ago}m ago</div>
      ${s.last_error ? `<div class="meta error" style="color:var(--bad)">${s.last_error}</div>` : ''}
    </div>`;
  }).join('');
  $("sourcesHealth").innerHTML = srcHtml;

  // User Preferences
  const qhText = dashboard.preferences.quiet_hours?.enabled 
    ? `${dashboard.preferences.quiet_hours.start}-${dashboard.preferences.quiet_hours.end}` 
    : 'disabled';
  $("prefTrigger").textContent = dashboard.preferences.trigger_mode;
  $("prefCap").textContent = dashboard.preferences.daily_cap;
  $("prefQuiet").textContent = qhText;

  // Recent Errors
  const errHtml = dashboard.recent_errors.length === 0 
    ? '<div class="mono" style="color:var(--good)">No errors in last 24h ✅</div>'
    : dashboard.recent_errors.map(e => `
      <div class="errorItem">
        <div class="id">run_id: ${e.run_id}</div>
        <div class="msg">${e.error}</div>
        <div class="ts">${e.ts ? new Date(e.ts).toLocaleString() : '--'}</div>
      </div>
    `).join('');
  $("recentErrors").innerHTML = errHtml;

  // 24h Throughput
  const thruText = dashboard.throughput_24h.length === 0 
    ? 'No data'
    : dashboard.throughput_24h.map((t, i) => {
      const ts = new Date(t.ts).toLocaleTimeString();
      const bar = '█'.repeat(Math.min(t.count, 20));
      return `${ts} ${bar} ${t.count}`;
    }).join('\n');
  $("throughputBox").textContent = thruText;

  const latest = runs.items?.[0];
  if(latest){
    $("pillRun").textContent = `RUN: ${latest.run_id} (${latest.status})`;
    $("pillNew").textContent = `NEW: ${latest.new_articles}`;
    $("pillLLM").textContent = `LLM: ${latest.llm_ok===true?'OK':latest.llm_ok===false?'FAIL':'--'}`;
    if(!$("logRunId").value) $("logRunId").value = String(latest.run_id);
  }

    if($('chkDev').checked){
      $('rawBox').textContent = j({health, metrics, runs, notis, dashboard});
    }else{
      $('rawBox').textContent = 'Dev mode off';
    }
  }catch(e){
    $('rawBox').textContent = `ERROR: ${e.message}`;
  }
}

async function refreshRuns(){
  const data = await getJSON("/api/runs?limit=30");
  const tb = $("runsBody"); tb.innerHTML="";
  for(const r of data.items){
    const tr=document.createElement("tr");
    tr.innerHTML = `<td>${r.run_id}</td><td>${r.started_at}</td><td>${r.status}</td><td>${r.new_articles}</td><td>${r.duration_ms??"--"}</td>
    <td><button class="btn" data-run="${r.run_id}">open</button></td>`;
    tb.appendChild(tr);
  }
  tb.querySelectorAll("button").forEach(btn=>{
    btn.addEventListener("click", async ()=>{
      const rid = btn.dataset.run;
      const d = await getJSON(`/api/runs/${rid}`);
      $("runDetail").textContent = j(d);
    })
  });
}

async function refreshEvents(){
  const q = $("evtQ").value || "";
  const data = await getJSON(`/api/events?limit=50&q=${encodeURIComponent(q)}`);
  const tb = $("evtBody"); tb.innerHTML="";
  for(const e of data.items){
    const tr=document.createElement("tr");
    tr.innerHTML = `<td>${e.event_id}</td><td>${e.last_seen_utc}</td><td>${e.score.toFixed(2)}</td><td><a href="#" data-eid="${e.event_id}">${e.title}</a></td>`;
    tb.appendChild(tr);
  }
  tb.querySelectorAll("a[data-eid]").forEach(a=>{
    a.addEventListener("click", async (ev)=>{
      ev.preventDefault();
      const eid = a.dataset.eid;
      const d = await getJSON(`/api/events/${eid}`);
      $("evtDetail").textContent = j(d);
      switchTab("events");
    })
  })
}

async function refreshSources(){
  const data = await getJSON("/api/sources");
  const tb = $("srcBody"); tb.innerHTML="";
  for(const s of data.items){
    const tr=document.createElement("tr");
    tr.innerHTML = `<td>${s.source_id}</td>
      <td><input type="checkbox" data-sid="${s.source_id}" ${s.enabled?'checked':''}></td>
      <td>${s.name}</td><td class="mono">${s.url}</td><td>${s.last_ok_at??"--"}</td><td>${s.last_error??""}</td>`;
    tb.appendChild(tr);
  }
  tb.querySelectorAll("input[type=checkbox]").forEach(chk=>{
    chk.addEventListener("change", async ()=>{
      await fetch(`/api/sources/${chk.dataset.sid}`, {method:"PATCH", headers:{"Content-Type":"application/json"}, body: JSON.stringify({enabled: chk.checked})});
      refreshSources();
    })
  })
}

async function refreshNotis(){
  const data = await getJSON("/api/notifications?limit=50");
  const tb = $("notiBody"); tb.innerHTML="";
  for(const n of data.items){
    const tr=document.createElement("tr");
    tr.innerHTML = `<td>${n.created_at}</td><td>${n.event_id??"--"}</td><td>${n.title}</td><td>${n.body}</td><td>${n.read}</td>`;
    tb.appendChild(tr);
  }
}

$("btnRun").addEventListener("click", async ()=>{
  const r = await postJSON("/api/trigger/ingest");
  alert("Triggered job: " + r.job_id);
});

$("btnRefresh").addEventListener("click", async ()=>{
  await refreshOverview(); await refreshRuns(); await refreshEvents(); await refreshSources(); await refreshNotis();
});

$("btnEvt").addEventListener("click", refreshEvents);
$("btnAddSource").addEventListener("click", async ()=>{
  const name=$("srcName").value||"RSS";
  const url=$("srcUrl").value;
  if(!url) return alert("url required");
  await fetch("/api/sources", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({name,url,weight:1.0})});
  $("srcUrl").value="";
  refreshSources();
});

$("btnPolicy").addEventListener("click", async ()=>{
  const eid = $("polEventId").value;
  if(!eid) return alert('event_id required');
  try{
    const d = await getJSON(`/api/policy/simulate?event_id=${encodeURIComponent(eid)}`);
    $('polOut').textContent = j(d);
  }catch(e){
    $('polOut').textContent = `ERROR: ${e.message}`;
  }
});

$("btnHealth").addEventListener("click", async ()=>{
  try{
    $("healthOut").textContent = j(await getJSON("/api/health"));
  }catch(e){
    $("healthOut").textContent = `ERROR: ${e.message}`;
  }
});

$("btnMetrics").addEventListener("click", async ()=>{
  try{
    $("metricsOut").textContent = j(await getJSON("/api/metrics"));
  }catch(e){
    $("metricsOut").textContent = `ERROR: ${e.message}`;
  }
});

$("btnQuery").addEventListener("click", async ()=>{
  const q=$("qText").value||"";
  const s=$("qSource").value||"";
  try{
    const d = await getJSON(`/api/search/articles?q=${encodeURIComponent(q)}&source=${encodeURIComponent(s)}&limit=80`);
    $("qOut").textContent = j(d);
  }catch(e){
    $("qOut").textContent = `ERROR: ${e.message}`;
  }
});

// -------- Settings (Daily Cap + Preferences) --------
async function refreshSettings(){
  try{
    // Check if settings elements exist before updating
    if(!$("capSlider")) return;
    
    const dashboard = await getJSON("/api/stats/dashboard");
    const prefs = dashboard.preferences;
    
    // Update cap slider and input
    if($("capSlider")) $("capSlider").value = prefs.alert_daily_cap || 10;
    if($("capInput")) $("capInput").value = prefs.alert_daily_cap || 10;
    
    // Update cap usage
    const used = dashboard.today_alerts_sent || 0;
    const total = prefs.alert_daily_cap || 10;
    if($("capUsage")) $("capUsage").textContent = `${used} / ${total}`;
    
    // Update cap bar
    const capPercent = Math.min(100, (used / total) * 100);
    const capBar = $("capBar");
    if(capBar){
      capBar.style.width = capPercent + '%';
      capBar.className = `bar ${capPercent > 80 ? 'warn' : capPercent > 100 ? 'bad' : 'good'}`;
    }
    
    // Update trigger mode
    if($("triggerMode")) $("triggerMode").value = prefs.trigger_mode || 'keyword';
    
    // Update min sources
    if($("minSources")) $("minSources").value = prefs.min_sources || 1;
    
    // Update quiet hours
    if($("quietHoursEnabled")){
      if(prefs.quiet_hours?.enabled){
        $("quietHoursEnabled").checked = true;
        if($("quietStart")) $("quietStart").value = prefs.quiet_hours.start || "23:00";
        if($("quietEnd")) $("quietEnd").value = prefs.quiet_hours.end || "08:00";
        if($("quietHoursDiv")) $("quietHoursDiv").style.display = "block";
      } else {
        $("quietHoursEnabled").checked = false;
        if($("quietHoursDiv")) $("quietHoursDiv").style.display = "none";
      }
    }
    
    // Refresh push history
    await refreshPushHistory();
  }catch(e){
    console.error("Failed to refresh settings:", e);
  }
}

async function refreshPushHistory(){
  try{
    const data = await getJSON("/api/push-history?limit=20");
    const tb = $("pushHistoryBody");
    tb.innerHTML = "";
    if(data.items && data.items.length > 0){
      for(const item of data.items){
        const tr = document.createElement("tr");
        tr.innerHTML = `
          <td>${item.created_at || '--'}</td>
          <td>${item.event_id || '--'}</td>
          <td>${item.title || '--'}</td>
          <td>${item.channel || '--'}</td>
          <td><span style="color: ${item.status==='success'?'var(--good)':'var(--bad)'}">${item.status || 'pending'}</span></td>
        `;
        tb.appendChild(tr);
      }
    } else {
      tb.innerHTML = '<tr><td colspan="5" style="text-align:center; color:var(--gray);">No push history</td></tr>';
    }
  }catch(e){
    console.error("Failed to refresh push history:", e);
  }
}

// Cap slider and input sync
$("capSlider").addEventListener("input", (e)=>{
  $("capInput").value = e.target.value;
});

$("capInput").addEventListener("change", (e)=>{
  let val = Math.max(1, Math.min(100, parseInt(e.target.value) || 10));
  $("capInput").value = val;
  $("capSlider").value = val;
});

// Save daily cap
$("btnSaveCap").addEventListener("click", async ()=>{
  const newCap = parseInt($("capInput").value) || 10;
  try{
    await patchJSON("/api/prefs", { alert_daily_cap: newCap });
    alert(`✅ Daily cap updated to ${newCap}`);
    await refreshSettings();
    await refreshOverview();
  }catch(e){
    alert(`❌ Failed to update cap: ${e.message}`);
  }
});

// Reset daily cap
$("btnResetCap").addEventListener("click", async ()=>{
  $("capInput").value = 3;
  $("capSlider").value = 3;
});

// Toggle quiet hours display
$("quietHoursEnabled").addEventListener("change", (e)=>{
  $("quietHoursDiv").style.display = e.target.checked ? "block" : "none";
});

// Save all preferences
$("btnSavePrefs").addEventListener("click", async ()=>{
  try{
    const payload = {
      trigger_mode: $("triggerMode").value,
      min_sources: parseInt($("minSources").value),
    };
    
    if($("quietHoursEnabled").checked){
      payload.quiet_hours = {
        enabled: true,
        start: $("quietStart").value || "23:00",
        end: $("quietEnd").value || "08:00",
        tz: "America/Chicago"
      };
    } else {
      payload.quiet_hours = { enabled: false };
    }
    
    await patchJSON("/api/prefs", payload);
    alert("✅ Preferences saved successfully");
    await refreshSettings();
    await refreshOverview();
  }catch(e){
    alert(`❌ Failed to save preferences: ${e.message}`);
  }
});

$("btnLogs").addEventListener("click", ()=>{
  const rid = $("logRunId").value;
  if(!rid) return alert("run_id required");
  $("logBox").textContent = "";
  if(logES) logES.close();
  logES = new EventSource(`/api/logs/stream?run_id=${encodeURIComponent(rid)}`);
  logES.onmessage = (ev)=>{
    try{
      const x = JSON.parse(ev.data);
      if(x.error) return appendLog("ERROR: " + x.error);
      appendLog(`[${x.ts}] ${x.level} ${x.message}`);
    }catch(e){
      appendLog(ev.data);
    }
  }
  logES.onerror = ()=>appendLog("SSE disconnected");
});

async function boot(){
  try {
    await refreshOverview();
    await refreshRuns();
    await refreshEvents();
    await refreshSources();
    await refreshNotis();
    if($("capSlider")) await refreshSettings();  // Only if settings tab exists
  } catch(e) {
    console.error("Boot error:", e);
  }

  setInterval(async ()=>{
    try {
      if($("chkAuto").checked){
        await refreshOverview();
        if(qs(".tab.on")?.dataset.tab==="runs") await refreshRuns();
        if(qs(".tab.on")?.dataset.tab==="events") await refreshEvents();
        if(qs(".tab.on")?.dataset.tab==="sources") await refreshSources();
        if(qs(".tab.on")?.dataset.tab==="notifications") await refreshNotis();
        if(qs(".tab.on")?.dataset.tab==="settings") await refreshSettings();
      }
    } catch(e) {
      console.error("Refresh error:", e);
    }
  }, 5000);
}
boot();
