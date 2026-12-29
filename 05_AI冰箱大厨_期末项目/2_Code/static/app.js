"use strict";
const $ = id => document.getElementById(id);
const esc = text => String(text ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = n => "₩" + n.toLocaleString("zh-CN");
const stamp = date => [date.getFullYear(), String(date.getMonth()+1).padStart(2,"0"), String(date.getDate()).padStart(2,"0")].join("-");
const localDay = () => stamp(new Date());
const pageNames = {fridge:"我的冰箱", menu:"今日菜单", orders:"采购清单", assistant:"厨房助手"};
const storageNames = {fridge:"冷藏", freezer:"冷冻", pantry:"常温"};
const orderNames = {pending_confirm:"待确认", over_budget:"超出预算", confirmed:"待到货", cancelled:"已撤销", delivered:"已到货"};
const activeOrders = ["pending_confirm","over_budget","confirmed"];
const S = {
  uid:"demo_user", day:localDay(), demo:false, page:"fridge", filter:"all", list:"active", tab:"agent",
  config:null, items:[], orders:[], profile:null, balance:null, report:null,
  rev:0, menuRev:0, promptRev:0, dialog:0, ready:false,
};
const today = () => S.day;
const userPath = () => encodeURIComponent(S.uid);
const user = () => ({user_id:S.uid});
const dated = () => ({...user(), today:today()});
const flag = (text,color="") => `<span class="flag ${color}">${esc(text)}</span>`;
function button(action, label, value="", cls="subtle", symbol="") {
  return `<button type="button" class="${cls}" data-act="${action}" data-v="${esc(value)}">${symbol ? icon(symbol) : ""}${esc(label)}</button>`;
}
function empty(title, desc, action="", fridge=false) {
  return `<div class="empty">${fridge ? '<img src="/empty.svg" alt="">' : '<span class="tile sage">'+icon("leaf")+'</span>'}
    <h3>${esc(title)}</h3><p>${esc(desc)}</p>${action}</div>`;
}
let toastTimer;
function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => $("toast").hidden=true, 3500);
}
function showError(err) {
  const box = $("modal").open ? $("modalError") : $("notice");
  box.textContent = err.message || "操作失败，请重试。";
  box.hidden = false;
  if (box.id === "notice") box.innerHTML += button("refresh","重新读取","","bare");
  box.scrollIntoView({block:"nearest"});
}
async function request(path, options={}) {
  const {json, timeout=40000, ...init} = options;
  if (json !== undefined) Object.assign(init, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(json)});
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const r = await fetch(path, {...init, signal:controller.signal, cache:"no-store"});
    const body = await r.json().catch(() => null);
    if (!r.ok) {
      const detail = body?.detail;
      const msg = typeof detail === "string" ? detail : detail?.[0]?.msg?.replace(/^Value error, /,"");
      const err = new Error(msg || `请求失败（${r.status}），请核对输入或稍后重试。`);
      err.status = r.status;
      throw err;
    }
    if (body == null) throw new Error("没有收到有效结果，请重新读取。");
    return {body, mode:r.headers.get("X-Model-Mode"), cost:r.headers.get("X-Cost-USD")};
  } catch (e) {
    if (e.name === "AbortError") throw new Error("请求超时，请先刷新查看结果，避免重复操作。");
    if (e instanceof TypeError) throw new Error("未连接到本地服务，请检查冰箱大厨是否已启动。");
    throw e;
  } finally { clearTimeout(timer); }
}
const get = async path => (await request(path)).body;
const post = async (path, json) => (await request(path,{json})).body;
function updateHeader() {
  const d = new Date(today()+"T12:00:00");
  $("dayLabel").textContent = (S.demo ? "模拟 · " : "") + d.toLocaleDateString("zh-CN",{month:"long",day:"numeric",weekday:"short"});
  $("demoBar").hidden = !S.demo;
  $("demoBar").innerHTML = `按 ${today()} 记录库存，预算和撤销时限使用真实时间。${button("real-day","回到今天","","bare")}`;
  if (S.config) {
    $("mode").innerHTML = `<span class="dot ${S.config.configured?"":"off"}"></span>${S.config.configured?"DeepSeek":"本地模式"}`;
    const count = S.orders.filter(o => activeOrders.includes(o.status)).length;
    $("orderDot").hidden = !count;
    $("orderDot").textContent = count || "";
    document.querySelector('[data-act="profile"]').title = "我的档案 · " + S.uid;
  }
}
function route() {
  S.page = Object.hasOwn(pageNames, location.hash.slice(1)) ? location.hash.slice(1) : "fridge";
  const title = pageNames[S.page];
  document.title = "冰箱大厨 · " + title;
  $("heading").textContent = title;
  document.querySelectorAll("nav a").forEach(a => {
    if (a.hash === "#"+S.page) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  });
  document.querySelectorAll(".view").forEach(v => v.hidden = v.id !== S.page || !S.ready);
  $("primary").hidden = S.page === "assistant";
  $("primary").disabled = !S.ready;
  $("primary").dataset.act = S.page === "orders" ? "shop" : "add";
  $("primary").innerHTML = icon("plus") + (S.page === "orders" ? "新建清单" : "添加食材");
  if (S.ready && S.page === "menu") renderMenu();
}
function clearAnswers() {
  ++S.promptRev;
  $("answer").replaceChildren();
  $("promptForm").querySelector("button").disabled = false;
}
async function refresh() {
  const rev = ++S.rev, id = userPath(), date = today();
  ++S.menuRev;
  invalidateMeal();
  $("notice").hidden = true;
  $("loading").hidden = S.ready;
  updateHeader();
  const values = await Promise.all([S.config || get("/status"), get("/profile/"+id),
    get(`/inventory/${id}?today=${date}`), get(`/inventory/${id}/report?today=${date}`),
    get("/order/list/"+id), get("/order/budget/"+id)]);
  if (rev !== S.rev) return;
  [S.config,S.profile,{items:S.items},S.report,S.orders,S.balance] = values;
  S.ready = true;
  $("loading").hidden = true;
  clearAnswers();
  updateHeader();
  renderStock();
  renderReport();
  renderOrders();
  renderAssistant();
  route();
}
function setFilter(id,val) {
  $(id).querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.v === val)));
}
const isSoon = i => !i.hold_reason && i.remaining_days <= S.config.soon_days;
function renderStock() {
  const all = S.items, near = all.filter(isSoon), hold = all.filter(i=>i.hold_reason);
  $("metrics").innerHTML = [["all","全部食材",all.length,"fridge"], ["soon","临近期限",near.length,"clock"], ["held","需核对",hold.length,"alert"]]
    .map(([key,title,n,symbol])=>`<button data-act="filter" data-v="${key}" aria-pressed="${S.filter === key}">
    <span class="tile ${key}">${icon(symbol)}</span><span>${title}<b>${n}<small> 批</small></b></span></button>`).join("");
  const query = $("search").value.trim(), storage = $("storageFilter").value;
  const shown = (S.filter === "held" ? hold : S.filter === "soon" ? near : all)
    .filter(i=>(!storage || i.storage === storage) && i.name.includes(query));
  $("clear").hidden = !all.length;
  $("menuHint").textContent = near.length ? `有 ${near.length} 批食材临近期限，看看能做什么。` : all.length ? "按现有食材，搭配两道家常菜。" : "添加食材，搭配一顿家常饭。";
  if (!all.length) {
    $("inventory").innerHTML = empty("冰箱里还没有食材","拍一张冰箱照片，或从食材清单中点选。",button("sample","用示例食材试试","","subtle","leaf"),true);
    return;
  }
  if (!shown.length) {
    $("inventory").innerHTML = empty("没有符合条件的食材","换个关键词，或查看全部批次。",button("reset-filter","查看全部"));
    return;
  }
  $("inventory").innerHTML = shown.map(i => {
    const rem = i.remaining_days;
    const title = i.hold_reason || (rem===0 ? "今日到期提醒" : `约 ${rem} 天`);
    const note = [storageNames[i.storage],i.purchase_date.slice(5).replace("-","/")+" 购入",i.opened?"已开封":""].filter(Boolean).join(" · ");
    return `<button class="stock-row" data-act="inspect" data-v="${i.id}">
      ${foodIcon(i.name)}<span class="grow"><b>${esc(i.name)}</b><small>${esc(note)}</small></span>
      <span class="estimate ${i.hold_reason ? "bad" : isSoon(i) ? "amber" : ""}">${esc(title)}
        ${!i.hold_reason ? `<progress value="${Math.min(Math.max(rem,0.3),7)}" max="7"></progress>` : ""}</span>${icon("right")}
    </button>`;
  }).join("");
}
function renderReport() {
  const r = S.report;
  const change = r.change_krw ? `比上个周期${r.change_krw>0?"多":"少"} ${money(Math.abs(r.change_krw))}` : "与上个周期持平";
  $("report").innerHTML = `<div class="row space"><h3>近 7 天记录</h3>${icon("chart")}</div>
    <small>${r.week_start.slice(5).replace("-","/")} — ${r.week_end.slice(5).replace("-","/")}</small>
    <div class="counts"><div><small>已用完</small><b>${r.used} 批</b></div><div><small>已丢弃</small><b>${r.discarded} 批</b></div>
    <div><small>丢弃率</small><b>${(r.discard_rate*100).toFixed(1).replace(/\.0$/,"")}%</b></div></div>
    <div class="row space"><span>估算浪费</span><b>${money(r.wasted_krw)}</b></div>
    <small>${change}</small>${r.discarded_items.length?`<small>丢弃了${esc(r.discarded_items.join("、"))}</small>`:""}`;
}
async function renderMenu() {
  const rev = ++S.menuRev;
  if (meal.open) refreshMeal();
  const possible = S.items.filter(i=>!i.hold_reason), near = possible.filter(isSoon);
  $("menuSummary").textContent = near.length ? "优先考虑 "+[...new Set(near.map(i=>i.name))].join("、") :
    `可用 ${possible.length} 批 · 已排除 ${S.items.length-possible.length} 批`;
  if (!S.items.length) {
    $("advice").innerHTML = '<div class="panel">'+empty("先添几样食材","确认入库后，这里会根据库存推荐菜谱。",button("add","添加食材","","","plus"),true)+'</div>';
    return;
  }
  $("advice").textContent = "正在搭配菜单…";
  try {
    const r = await post("/advise/recommend", {...dated(),on_hand_only:$("onHand").checked});
    if (rev!==S.menuRev) return;
    S.dishes = r.dishes;
    const alerts = [];
    if (r.expired.length) alerts.push("已排除超期批次（"+r.expired.join("、")+"），同名其他批次单独判断。");
    if (r.withheld.length) alerts.push("有待核对的批次（"+r.withheld.join("、")+"）。");
    if (r.excluded_for_allergy.length) alerts.push(`按档案排除 ${r.excluded_for_allergy.length} 道菜。`);
    const cards = r.dishes.map((d,i)=>{
      const enough = !d.missing.length, short = Math.max(0,d.missing_krw - S.balance.available);
      return `<article class="panel dish pad">
        <div class="row space"><div class="art">${[...d.uses,...d.missing].slice(0,3).map(foodIcon).join("")}</div>
        ${flag(enough?"食材齐全":"还缺 "+d.missing.length+" 样",enough?"sage":"gold")}</div>
        <h2>${esc(d.name)}</h2><p>${esc(d.explanation)}</p>
        <div class="row">${d.uses.map(n=>flag(n+(d.uses_soon.includes(n)?" · 先用":""),d.uses_soon.includes(n)?"gold":"sage")).join("")}
          ${d.missing.map(n=>flag("缺 "+n,"rose")).join("")}</div>
        <details class="method"><summary>查看做法</summary><ol>${d.steps.map(s=>`<li>${esc(s)}</li>`).join("")}</ol>
        <small>主料清单不含基础调味品，请核对额外配料。<a href="https://www.foodsafety.gov/food-safety-charts/safe-minimum-internal-temperatures" target="_blank" rel="noopener noreferrer">烹饪温度参考</a></small></details>
        <details><summary>推荐依据</summary><small>${esc(d.source)} · 得分 ${d.score}<br>临期度 ${d.score_detail.urgency} × 2 ＋ 覆盖率 ${d.score_detail.coverage} − 缺料数 ${d.score_detail.missing} × 0.3</small></details>
        <div class="push">${short?`<small class="bad">超过剩余预算 ${money(short)}</small>`:""}
        <div class="row">${enough?button("cook","做好了，记录用量",i,"","check"):button("draft","补齐食材 · "+money(d.missing_krw),i,"","bag")}
          ${button("meal-add",meal.selected.includes(d.name)?"查看搭配":"加入搭配",d.name)}</div></div>
      </article>`;
    }).join("");
    $("advice").innerHTML = (alerts.length?`<div class="notice warn">${esc(alerts.join(" "))}</div>`:"")+
      (cards?`<div class="dish-grid">${cards}</div>`:'<div class="panel">'+empty("暂时没有匹配的菜谱","可以添加其他食材，或调整“只看食材齐全”。",button("add","添加食材"))+"</div>");
  } catch (e) {
    if (rev===S.menuRev) { $("advice").textContent=""; showError(e); }
  }
}

function renderOrders() {
  setFilter("orderFilter",S.list);
  const b = S.balance;
  $("balance").innerHTML = `<div class="row space"><h3>近 7 天预算</h3>${button("profile","调整","","bare","edit")}</div>
    <small>可用金额</small><strong class="amount">${money(b.available)}</strong>
    <progress max="${b.weekly_budget||1}" value="${Math.min(b.spent,b.weekly_budget)}"></progress>
    <div class="row space"><small>已用 ${money(b.spent)}</small><small>上限 ${money(b.weekly_budget)}</small></div>
    ${b.spent>b.weekly_budget?'<small class="bad">已超出当前预算</small>':""}
    <p>已确认和已到货的采购计入预算，撤销后释放额度。</p>`;
  const open = S.list==="active";
  const list = S.orders.filter(o=>activeOrders.includes(o.status)===open);
  $("ordersList").innerHTML = list.map(o=>{
    const confirmed = o.status==="confirmed", over = o.status==="over_budget";
    const canCancel = confirmed && Date.now() <= Date.parse(o.cancel_deadline);
    return `<article class="panel pad order">
      <div class="row space"><h3>${esc(o.dish_names?.join("、") || o.dish_name || "自选食材")}</h3>${flag(orderNames[o.status],over?"rose":confirmed?"gold":"sage")}</div>
      <small>${esc(o.created_at.replace("T"," ").slice(0,16))} · 模拟采购</small>
      <div class="lines">${o.items.map(l=>`<div class="row space"><span>${esc(l.name)} · ${esc(l.unit)} × ${l.qty}</span><span>${money(l.subtotal)}</span></div>`).join("")}</div>
      <div class="row space"><b>合计</b><b>${money(o.total)}</b></div>
      ${over?`<small class="bad">超过剩余预算 ${money(o.total-b.available)}，暂不能确认。</small>`:""}
      ${confirmed?`<small>${canCancel?esc(o.cancel_deadline.replace("T"," ").slice(5))+" 前可撤销":"已过撤销时限"} · ${esc(o.platform_order_id)}</small>`:""}
      ${open?`<div class="row actions">
        ${!over?button(confirmed?"deliver":"confirm-order",confirmed?"模拟到货并入库":"确认采购 "+money(o.total),o.id,""):""}
        ${(!confirmed||canCancel)?button("cancel-order",confirmed?"撤销订单":"作废草案",o.id):""}</div>`:""}
    </article>`;
  }).join("") || '<div class="panel">'+empty(open?"没有待处理的清单":"还没有历史记录",open?"可从今日菜单补齐食材，也可以手动添加。":"到货或已撤销的采购会出现在这里。",open?button("shop","新建清单","","subtle","plus"):"")+"</div>";
}
const samples = {
  agent:["只用冰箱里的食材，推荐一道菜","有哪些快过期的食材？","推荐两道菜，帮我合并购物清单"],
  ask:["开封的豆腐怎么保存？","生鸡肉冷藏能放几天？","哪些菜含有乳制品？"],
};
const toolNames = {get_profile:"核对过敏原",predict_remaining:"检查批次",recommend_dishes:"筛选菜谱",ask_storage:"查阅资料",draft_shopping_list:"列出采购草案"};
function renderAssistant() {
  setFilter("assistantFilter",S.tab);
  const ask = S.tab==="ask";
  $("promptTitle").textContent = ask ? "想了解哪种食材？" : "这顿饭有什么要求？";
  $("askLabel").textContent = ask ? "查询资料" : "安排一餐";
  $("prompt").placeholder = samples[S.tab][0];
  $("sendNote").textContent = S.config.configured ?
    "将问题发送给 DeepSeek，请勿输入私人资料。" : "当前使用本地资料和规则。";
  $("ideas").innerHTML = samples[S.tab].map((t,i)=>button("example",t,i,"idea","right")).join("");
}
function switchAssistant(tab) {
  clearAnswers();
  S.tab = tab;
  $("prompt").value = "";
  renderAssistant();
  if (S.page!=="assistant") location.hash="assistant";
}
function references(r) {
  if (!r?.sources?.length) return "";
  return '<div class="sources">'+r.sources.map((s,i)=>{
    const url = r.links?.[i] || "";
    return url.startsWith("https://") ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(s)}${icon("external")}</a>` : esc(s);
  }).join("")+"</div>";
}
$("promptForm").addEventListener("submit",async e=>{
  e.preventDefault();
  const goal = $("prompt").value.trim();
  if (goal.length<2) return toast("请输入完整问题。");
  const rev = ++S.promptRev, ask = S.tab==="ask", submit = e.target.querySelector("button");
  submit.disabled=true;
  $("answer").textContent = "正在整理结果…";
  try {
    const {body:r,mode,cost} = await request(ask?"/ask":"/agent/run",{json:ask?{question:goal}:{...dated(),goal},timeout:65000});
    if (rev!==S.promptRev) return;
    const pending = r.pending_action;
    const source = mode==="fallback" ? "DeepSeek 暂不可用，已用本地规则或资料" :
      mode==="deepseek" ? "DeepSeek + 本地核对" : "本地处理";
    const trace = (r.steps || []).map(step=>flag(toolNames[step.tool]||step.tool,"sage")).join("");
    const text = r.report || r.answer;
    $("answer").innerHTML = `<div class="row">${trace}</div>
      <p class="answer-text">${esc(text)}</p>
      ${references(ask?r:r.steps.find(s=>s.tool==="ask_storage")?.result)}
      ${pending?`<div class="approval">
        <b>${esc(pending.dish_name)} · ${esc(pending.items.join("、"))} · ${money(pending.total)}</b>
        <small>已用 ${money(pending.spent_before)} / 上限 ${money(pending.weekly_budget)} · 模拟采购</small>
        <div class="row actions">${pending.status==="pending_confirm"?button("approve","确认采购 "+money(pending.total),r.run_id,""):""}
        ${button("reject","作废草案",r.run_id)}<a href="#orders">查看清单</a></div></div>`:""}
      <small>${source}${cost && Number(cost)>0?" · 估算 $"+esc(cost):""}</small>`;
    if (pending) {
      S.pending = {id:r.run_id,total:pending.total};
      const orders = await get("/order/list/"+userPath());
      if (rev!==S.promptRev) return;
      S.orders = orders;
      S.list = "active";
      updateHeader();
      renderOrders();
    }
  } catch (err) {
    if (rev===S.promptRev) $("answer").textContent = err.message;
  } finally {
    if (rev===S.promptRev) submit.disabled=false;
  }
});

function resetFilters() {
  S.filter = "all";
  $("search").value = $("storageFilter").value = "";
}
async function changeDay(day) {
  S.day = day;
  S.demo = day !== localDay();
  resetFilters();
  await refresh();
}
async function readAction(action,v) {
  if (action.startsWith("meal-")) return mealAction(action,v);
  switch (action) {
    case "refresh": return refresh();
    case "reset-filter": resetFilters(); return renderStock();
    case "filter": S.filter=v; return renderStock();
    case "order-filter": S.list=v; return renderOrders();
    case "ask-tab": return switchAssistant("ask");
    case "assist-tab": return switchAssistant(v);
    case "example": $("prompt").value = samples[S.tab][Number(v)]; return $("prompt").focus();
    case "real-day": return changeDay(localDay());
    default: return dialogAction(action,v);
  }
}
document.addEventListener("click",async e=>{
  const b = e.target.closest("[data-act]");
  if (!b || b.disabled) return;
  const action = b.dataset.act;
  if (!S.ready && !["refresh","close"].includes(action)) return;
  e.preventDefault();
  b.disabled=true;
  try { await readAction(action,b.dataset.v); }
  catch(err) { showError(err); }
  finally { b.disabled=false; }
});
$("search").addEventListener("input",renderStock);
$("storageFilter").addEventListener("change",renderStock);
$("onHand").addEventListener("change",renderMenu);
window.addEventListener("hashchange",()=>{
  if ($("modal").open && !S.saving) $("modal").close();
  route();
  window.scrollTo(0,0);
});
document.addEventListener("visibilitychange",()=>{
  if (!document.hidden && S.ready && !$("modal").open && !S.demo && localDay()!==S.day) changeDay(localDay()).catch(showError);
});
route();
refresh().catch(err=>{ $("loading").hidden=true; showError(err); });
