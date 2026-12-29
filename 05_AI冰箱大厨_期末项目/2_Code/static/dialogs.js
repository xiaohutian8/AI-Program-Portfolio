"use strict";

const modal = $("modal");
let submitModal = null, previewUrl = null;
function releasePreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
}
function openForm(title, html, confirmText, submit, extra="", options={}) {
  releasePreview();
  ++S.dialog;
  $("modalTitle").textContent = title;
  $("modalBody").innerHTML = html;
  $("modalError").hidden = true;
  $("modalActions").innerHTML = extra + (confirmText ?
    `<button class="${options.danger?"danger":""}" type="submit">${esc(confirmText)}</button>` : "");
  $("modalActions").hidden = !$("modalActions").innerHTML;
  submitModal = submit;
  modal.classList.toggle("wide",Boolean(options.wide));
  if (!modal.open) modal.showModal();
  modal.scrollTop=0;
}
modal.addEventListener("close",()=> {
  if (modal.open) return;
  ++S.dialog;
  releasePreview();
  $("modalBody").replaceChildren();
  submitModal=null;
});
modal.addEventListener("cancel",e=>{ if (S.saving) e.preventDefault(); });
$("modalForm").addEventListener("submit",async e=>{
  e.preventDefault();
  if (!submitModal || S.saving) return;
  const rev = S.dialog;
  const submit = $("modalActions").querySelector("[type=submit]");
  const title = submit?.textContent;
  $("modalError").hidden=true;
  S.saving=true;
  if (submit) { submit.disabled=true; submit.textContent="处理中…"; }
  modal.setAttribute("aria-busy","true");
  try { await submitModal(); }
  catch(err) {
    if (S.dialog===rev || !modal.open) showError(err);
    if (err.status===409 || err.status===404) refresh().catch(showError);
  } finally {
    S.saving=false;
    modal.removeAttribute("aria-busy");
    if (submit) { submit.disabled=false; submit.textContent=title; }
  }
});
async function changed(message, jump="") {
  modal.close();
  toast(message);
  if (jump==="fridge") resetFilters();
  if (jump==="orders") S.list="active";
  if (jump && S.page!==jump) location.hash=jump;
  await refresh();
}
function confirmAction(title, message, ok, action, danger=false) {
  openForm(title,`<p>${esc(message)}</p>`,ok,action,button("close","返回"),{danger});
}
function profile() {
  const p = S.profile, tags = S.config.allergens, unknown = p.allergens.filter(a=>!tags.includes(a));
  openForm("我的档案",`
    <div class="field"><label for="uid">本地档案名</label>
      <div class="inline"><input type="text" id="uid" value="${esc(S.uid)}" maxlength="64" required autocomplete="off">${button("switch-user","切换")}</div>
      <small>更改名字后先切换再编辑。档案名仅用于区分本机数据。</small>
    </div>
    <div class="field"><label for="budget">近 7 天采购上限（韩元）</label>
      <input type="number" id="budget" required min="0" max="1000000000" step="1" value="${p.weekly_budget}"></div>
    <fieldset><legend>需要避开的过敏原</legend>
      <div class="picks">${tags.map(a=>`<label><input type="checkbox" name="allergen" value="${esc(a)}" ${p.allergens.includes(a)?"checked":""}><span>${esc(a)}</span></label>`).join("")}</div>
      <small>目前只检查这 7 类标签，仍需自行核对包装、调味品和交叉接触风险。</small>
    </fieldset>${unknown.length?`<div class="notice warn">暂不支持 ${esc(unknown.join("、"))}。保存会移除这些旧标签，请谨慎核对。</div>`:""}`,
    "保存档案",async()=>{
      if ($("uid").value.trim()!==S.uid) throw new Error("请先切换到目标档案，再保存修改。");
      const allergens=Array.from(modal.querySelectorAll("input[name=allergen]:checked"),x=>x.value);
      await post("/profile",{...user(),allergens,weekly_budget:Number($("budget").value)});
      const updated = JSON.stringify([...allergens].sort())!==JSON.stringify([...S.profile.allergens].sort());
      const resetPicks = updated && meal.selected.length>0;
      if (resetPicks) {
        meal.selected = [];
        invalidateMeal();
        mealHeader();
      }
      await changed(resetPicks?"过敏档案已更新，请重新选菜。":"档案已保存，推荐和采购条件已更新。");
    });
}
async function switchUser() {
  const name = $("uid").value.trim();
  if (!/^[\p{L}\p{N}._@-]{1,64}$/u.test(name) || name==="." || name==="..") throw new Error("请输入 1 至 64 个汉字、字母、数字或 . _ @ -");
  const id = S.dialog;
  const p = await get("/profile/"+encodeURIComponent(name));
  if (id!==S.dialog || !modal.open) return;
  resetMeal();
  S.uid=p.user_id;
  S.ready=false;
  S.items=[]; S.orders=[]; S.pending=null;
  $("prompt").value="";
  resetFilters();
  clearAnswers();
  route();
  await changed("已切换本地档案");
}
function showClock() {
  openForm("库存日期",`<div class="field"><label for="newDay">选择日期</label>
    <input type="date" id="newDay" min="2000-01-01" max="2100-12-31" required value="${today()}"></div>
    <div class="row">${button("shift","今天","0")}${button("shift","+1 天","1")}${button("shift","+3 天","3")}</div>
    <p>用来演示库存随时间变化。新增、用完或丢弃的记录会按所选日期保存，切换日期不会撤销操作。预算和撤销时限始终按真实时间计算。</p>`,
    "应用日期",async()=>{ const day=$("newDay").value; modal.close(); await changeDay(day); });
}
function showMode() {
  openForm("模型与隐私",`<p>${S.config.configured?`后端已配置 DeepSeek。文字用 ${esc(S.config.text_model)}，照片用 ${esc(S.config.photo_model)}。连接失败时可继续手动录入和本地推荐。`:
    "当前使用本地模式。可在服务端设置 DEEPSEEK_API_KEY 后重启，开启拍照识别和问题理解。"}</p>
    <p>只有主动使用拍照识别或厨房助手时才会请求模型。照片在发送前会去除元数据，问题可能附带公共食材目录或参考段落。用户名、库存、档案和采购记录不会作为模型上下文上传。</p>
    <p>数据保存在运行服务的电脑上，档案没有登录保护。请仅在可信设备本地使用。</p>`,"知道了",()=>modal.close());
}
function foodPicker(selected=[]) {
  return `<div class="picks foods">${S.config.ingredients.map(it=>
    `<label><input type="checkbox" name="food" value="${esc(it.name)}" ${selected.includes(it.name)?"checked":""}>
      <span>${foodIcon(it.name)}${esc(it.name)}</span></label>`).join("")}</div>`;
}
const chosen = () => Array.from(modal.querySelectorAll('input[name="food"]:checked'),i=>i.value);
function add(mode="manual",initial="") {
  const photo = mode==="photo";
  openForm("添加食材",`<div class="segmented">
      <button type="button" data-act="add" aria-pressed="${!photo}">${icon("edit")}手动添加</button>
      <button type="button" data-act="photo" aria-pressed="${photo}">${icon("camera")}拍照识别</button></div>
    ${photo ? `<div class="field"><label for="photo">选择一张食材照片</label>
      <input id="photo" type="file" accept="image/jpeg,image/png,image/webp" required ${S.config.configured?"":"disabled"}>
      <img id="preview" alt="待识别的照片预览" hidden>
      <small>JPG、PNG 或 WebP，最多 8 MB、2400 万像素。</small></div>
      <p>${S.config.configured?"点击识别后，服务器会缩小照片、去除元数据并交给 DeepSeek。请避开人脸和私人信息。":"服务端未配置 DeepSeek，暂时无法识别照片。请切换到手动添加。"}</p>` :
      `<div class="field"><label for="manual">输入名称或点选下方食材</label>
        <input type="text" id="manual" placeholder="例如　西红柿、鸡蛋、豆腐" value="${esc(initial)}" maxlength="1000" autocomplete="off">
        <small>支持空格、顿号或逗号分隔。同名食材合为一批。</small></div>${foodPicker()}`}`,
    photo?(S.config.configured?"发送给 DeepSeek 识别":"手动添加"):"下一步，核对食材",async()=>{
      if (photo && !S.config.configured) return add();
      const form = new FormData();
      form.append("user_id",S.uid);
      if (photo) {
        const file = $("photo").files[0];
        if (!file || file.size>8*1024*1024) throw new Error("请选择 8 MB 以内的照片。");
        form.append("photo",file,"image");
      } else {
        const names = [$("manual").value.trim(),...chosen()].filter(Boolean);
        if (!names.length) throw new Error("请先输入或选择食材。");
        form.append("manual",names.join("、"));
      }
      const r = await request("/advise/recognize",{method:"POST",body:form});
      review(r.body,false);
    }, "",{wide:!photo});
  if (photo) $("photo").onchange=()=>{
    releasePreview();
    const file = $("photo").files[0];
    $("preview").hidden=true;
    $("modalError").hidden=true;
    if (!file) return;
    if (file.size>8*1024*1024) return showError(new Error("请选择 8 MB 以内的照片。"));
    previewUrl = URL.createObjectURL(file);
    $("preview").src=previewUrl;
    $("preview").hidden=false;
  };
}
function review(r,sample=false) {
  const photo = r.source==="vision_llm";
  const daysAgo = n=>{ const d = new Date(today()+"T12:00:00"); d.setDate(d.getDate()-n); return stamp(d); };
  openForm("核对入库",`
    <p>${sample?"这是示例预览，确认后才会存入当前档案。":"每行代表一批。取消勾选可跳过该食材。"}${r.needs_review?"低置信度或过敏原命中的食材默认不选。":""}</p>
    ${r.ingredients.map((it,k)=>{
      const info = S.config.ingredients.find(f=>f.name===it.name);
      const date = sample ? daysAgo(({番茄:1,鸡蛋:2,菠菜:3,豆腐:1})[it.name]||0) : today();
      return `<fieldset class="batch" data-index="${k}"><div class="row space">
        <label class="row"><input class="include" type="checkbox" ${it.needs_review?"":"checked"}>${foodIcon(it.name)}<b>${esc(it.name)}</b></label>
        <span class="row">${photo?flag("置信度 "+Math.round(it.confidence*100)+"%",it.confidence<.7?"gold":""):""}
        ${it.allergens.length?flag((it.allergen_hit?"过敏提醒 · ":"含 ")+it.allergens.join("、"),it.allergen_hit?"rose":""):""}</span></div>
        <div class="fields"><label>购买日期<input class="bought" type="date" value="${date}" max="${today()}" required></label>
          <label>存放位置<select class="store">${info.storage.map(s=>`<option value="${s}">${storageNames[s]}</option>`).join("")}</select></label>
          <label>包装截止日（选填）<input class="until" type="date" min="${date}"></label></div>
        <div class="row open-row"><label class="row"><input type="checkbox" class="opened">已开封</label>
          <label class="open-date" hidden>开封日期 <input class="opened-date" type="date" value="${today()}" max="${today()}" min="${date}"></label></div>
      </fieldset>`;
    }).join("")}`,"确认入库",async()=>{
      const items=[];
      for (const row of modal.querySelectorAll(".batch")) {
        if (!row.querySelector(".include").checked) continue;
        const item = r.ingredients[Number(row.dataset.index)], opened=row.querySelector(".opened").checked;
        items.push({name:item.name,confidence:item.confidence,storage:row.querySelector(".store").value,opened,
          purchase_date:row.querySelector(".bought").value,use_by:row.querySelector(".until").value||null,
          opened_date:opened?row.querySelector(".opened-date").value:null});
      }
      if (!items.length) throw new Error("请勾选至少一批需要入库的食材。");
      const res=await post("/inventory",{...dated(),source:photo?"photo":"manual",items});
      await changed(`已存入 ${res.saved} 批食材`,"fridge");
    },button("add","重新选择"),{wide:true});
  for (const row of modal.querySelectorAll(".batch")) {
    const item = r.ingredients[Number(row.dataset.index)];
    const info = S.config.ingredients.find(f=>f.name===item.name);
    const update = ()=>{
      const active = row.querySelector(".include").checked, opened = row.querySelector(".opened").checked;
      row.querySelectorAll("input:not(.include), select").forEach(el=>el.disabled=!active);
      row.querySelector(".open-date").hidden=!opened;
      row.querySelector(".opened-date").disabled=!active||!opened;
      row.querySelector(".opened-date").required=opened;
      row.querySelector(".opened-date").min=row.querySelector(".until").min=row.querySelector(".bought").value;
      const select = row.querySelector(".store");
      for (const opt of select.options) opt.disabled=opened && !info.opened_storage.includes(opt.value);
      if (select.selectedOptions[0]?.disabled) select.value="fridge";
    };
    row.onchange=update;
    update();
  }
}

function inspect(item) {
  if (!item) throw new Error("库存已变动，请刷新。");
  const future = (item.opened_date||item.purchase_date)>today();
  openForm(item.name,`<div class="row">${foodIcon(item.name)}${flag(storageNames[item.storage],"sage")}
    ${flag(item.opened?"已开封":"未开封")}${item.allergen_hit?flag("过敏提醒","rose"):""}</div>
    <dl><dt>购买日期</dt><dd>${item.purchase_date}</dd>
    <dt>包装截止日</dt><dd>${item.use_by || "未填写"}</dd>
    ${item.opened?`<dt>开封日期</dt><dd>${item.opened_date||"未记录"}</dd>`:""}
    <dt>预计剩余</dt><dd>${item.hold_reason ? esc(item.hold_reason) : `约 ${item.remaining_days} 天`}</dd>
    <dt>估算方法</dt><dd>${item.method==="model"?"XGBoost + 参考表":"参考表"}</dd>
    ${!item.hold_reason?`<dt>参考范围</dt><dd>${Math.max(0,item.low)} 至 ${Math.max(0,item.high)} 天</dd>
      <dt>规则上限</dt><dd>${item.baseline_days} 天</dd>`:""}</dl>
    <small>估算基于合成数据，只作提醒。超过期限或存放条件不明时，请勿依靠本工具判断能否食用。</small>
    ${future?'<p class="bad">请先将库存日期调整到购买或开封之后。</p>':""}`,null,null,
    future?button("close","知道了"):button("discard","丢弃",item.id,"destructive","trash")+
       (!item.opened&&!item.hold_reason?button("mark-open","记录开封",item.id):"")+button("use","已用完",item.id,"","check"));
}
function manualShop() {
  openForm("新建采购清单",`<p>可用预算 ${money(S.balance.available)}。每样食材采购一份，下一步可核对规格和金额。</p>
    ${foodPicker()}<div class="lines" id="quote"></div>`,"生成草案",async()=>{
    if (!chosen().length) throw new Error("请选择要采购的食材。");
    await post("/order/draft",{...dated(),items:chosen()});
    await changed("草案已生成，请核对后确认。","orders");
  },"",{wide:true});
  modal.querySelector(".foods").onchange = ()=>{
    const items = S.config.ingredients.filter(i=>chosen().includes(i.name));
    $("quote").innerHTML=items.map(i=>`<div class="row space"><span>${esc(i.name)} · ${esc(i.unit)}</span>${money(i.price)}</div>`).join("")+
      `<b>共 ${money(items.reduce((s,i)=>s+i.price,0))}</b>`;
  };
}
async function dialogAction(action, v) {
  if (S.saving) return;
  const stock = S.items.find(i=>i.id===Number(v)), dish=S.dishes?.[Number(v)];
  switch(action) {
    case "mode": return showMode();
    case "close": return modal.close();
    case "profile": return profile();
    case "switch-user": return switchUser();
    case "clock": return showClock();
    case "shift": {
      const d = v==="0"?new Date():new Date(($("newDay").value||today())+"T12:00:00");
      d.setDate(d.getDate()+Number(v));
      $("newDay").value=stamp(d);
      return;
    }
    case "add": return add();
    case "photo": return add("photo");
    case "sample": {
      const form=new FormData();
      form.append("user_id",S.uid);
      form.append("manual","番茄、鸡蛋、菠菜、豆腐、青椒");
      const rev=S.rev;
      const r=await request("/advise/recognize",{method:"POST",body:form});
      if (rev===S.rev && S.page==="fridge" && !modal.open) review(r.body,true);
      return;
    }
    case "inspect": return inspect(stock);
    case "mark-open": {
      return openForm("记录开封",`<div class="field"><label for="openDay">${esc(stock.name)}的开封日期</label>
        <input type="date" id="openDay" min="${stock.purchase_date}" max="${today()}" value="${today()}" required></div>
        <p>记录后会重新估算剩余时间。开封不会延长原来的期限。</p>`,"确认开封",async()=>{
          await post(`/inventory/${v}/open`,{...dated(),opened_date:$("openDay").value});
          await changed("已记录开封日期");
        });
    }
    case "use":
    case "discard": {
      const discard=action==="discard";
      return confirmAction(discard?"记录丢弃":"记录用完", `将 ${stock.purchase_date} 购入的${stock.name}标记为${discard?"已丢弃":"已用完"}。这批食材会从库存移至近 7 天记录。`,
        discard?"确认丢弃":"确认用完", async()=>{
          await post(`/inventory/${stock.id}/status`,{...user(),when:today(),status:discard?"discarded":"used"});
          await changed("库存和近 7 天记录已更新。");
        },discard);
    }
    case "clear": return confirmAction("清空在库食材？",`将删除当前档案在库的 ${S.items.length} 批食材，无法撤回。历史记录和订单保留。`,"确认清空",async()=>{
      await request("/inventory/"+userPath(),{method:"DELETE"});
      resetFilters();
      await changed("已清空在库食材。");
    },true);
    case "cook": {
      const batch = dish.batch_ids.map(id=>S.items.find(x=>x.id===id));
      const lines = batch.map(i=>`<li>${esc(i.name)} · ${i.purchase_date} 购入 · ${storageNames[i.storage]}</li>`).join("");
      return openForm("记录用量",`<p>做好${esc(dish.name)}后，将下列整批食材标记为用完。只用了部分时请保留库存。</p><ul>${lines}</ul>`,"已全部用完",async()=>{
        await post("/inventory/cook",{...dated(),dish_name:dish.name,batch_ids:dish.batch_ids});
        await changed("已记录 "+dish.name+" 的用量。");
      },button("close","保留库存"));
    }
    case "shop": return manualShop();
    case "draft": {
      return confirmAction("补齐"+dish.name+"的食材", `清单包括${dish.missing.join("、")}，预计 ${money(dish.missing_krw)}。这一步只生成模拟采购草案。`,
        "生成草案",async()=>{
          await post("/order/draft",{...dated(),dish_name:dish.name});
          await changed("采购草案已生成。","orders");
        });
    }
    case "approve":
    case "reject": {
      if (S.pending?.id!==v) throw new Error("草案已变化，请查看采购清单。");
      const ok=action==="approve";
      return confirmAction(ok?"确认模拟采购":"作废草案",ok?`确认金额 ${money(S.pending.total)}。模拟下单不会扣款。`:"作废后不会生成订单。",
        ok?"确认采购":"确认作废",async()=>{
          await post("/agent/approve",{...user(),run_id:v,approved:ok,expected_total:S.pending.total});
          await changed(ok?"已确认模拟采购。":"草案已作废。","orders");
        });
    }
    case "confirm-order":
    case "cancel-order":
    case "deliver": {
      const o=S.orders.find(o=>o.id===v);
      if (!o) throw new Error("清单已变动，请刷新。");
      const [path,title,desc,done]={
        "confirm-order":["confirm","确认模拟采购","合计 "+money(o.total)+"，模拟采购不会扣款。确认后 30 分钟内可以撤销。","采购已确认。"],
        "cancel-order":["cancel",o.status==="confirmed"?"撤销订单":"作废草案","该操作无法撤回。","已撤销。"],
        deliver:["deliver","确认模拟到货","将于 "+today()+" 按冷藏、未开封入库。到货后无法撤销。","已到货，食材已放进冰箱。"],
      }[action];
      return confirmAction(title,o.items.map(i=>i.name).join("、")+"。"+desc,title,async()=>{
        const body = path==="confirm"?{...user(),expected_total:o.total}:path==="deliver"?dated():user();
        await post(`/order/${encodeURIComponent(o.id)}/${path}`,body);
        if (path!=="confirm") S.list="complete";
        await changed(done);
      },path==="cancel");
    }
  }
}
