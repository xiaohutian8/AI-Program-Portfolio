"use strict";

// Picks live only in this tab. A saved draft is the first write to the kitchen database.
const meal = {open:false, selected:[], preview:null, revision:0};

function mealHeader() {
  const count = meal.selected.length;
  $("mealToggle").textContent = meal.open ? "收起搭配" : count ? "查看搭配" : "选菜搭配";
  $("mealToggle").setAttribute("aria-expanded",String(meal.open));
  $("mealBody").hidden = !meal.open;
  $("mealHint").textContent = count ? `已选 ${count} 道菜 · ${meal.selected.join("、")}` :
    "选几道菜，合并缺料和预算。空冰箱也能选。";
  $("clearMeal").hidden = !count;
  for (const b of document.querySelectorAll('#advice [data-act="meal-add"]')) {
    b.textContent = meal.selected.includes(b.dataset.v) ? "查看搭配" : "加入搭配";
  }
}

function invalidateMeal() {
  ++meal.revision;
  meal.preview = null;
  $("mealChoices").replaceChildren();
  $("mealExpand").hidden = true;
  $("mealList").replaceChildren();
  $("mealCount").textContent = "";
  $("mealChoicesTitle").textContent = "选菜";
  $("mealBody").removeAttribute("aria-busy");
}

function expandChoices(expanded) {
  $("mealChoices").classList.toggle("expanded",expanded);
  $("mealExpand").textContent = expanded ? "收起菜谱" : "展开全部菜谱";
  $("mealExpand").setAttribute("aria-expanded",String(expanded));
}

function resetMeal() {
  expandChoices(false);
  meal.open = false;
  meal.selected = [];
  invalidateMeal();
  mealHeader();
}

function renderChoices(plan) {
  const target = $("mealChoices"), scrollTop = target.scrollTop;
  const focus = target.contains(document.activeElement) ? document.activeElement.dataset.v : null;
  $("mealChoicesTitle").textContent = `可选 ${plan.choices.length} 道` + (plan.excluded_count ? ` · 按档案排除 ${plan.excluded_count} 道` : "");
  target.innerHTML = plan.choices.map(d => {
    const picked = plan.selected.includes(d.name);
    const desc = d.missing.length ? `缺 ${d.missing.length} 样` : "主料齐全";
    return `<button type="button" class="meal-pick" data-act="meal-pick" data-v="${esc(d.name)}"
      aria-pressed="${picked}" title="${esc(d.ingredients.join("、"))}">
      <span>${esc(d.name)}</span>${icon(picked?"check":"plus")}
      <small>${desc}${d.soon.length?" · 临期优先":""}</small></button>`;
  }).join("") || "<p>当前档案下没有可选的菜。</p>";
  $("mealExpand").hidden = plan.choices.length<=6;
  target.scrollTop = scrollTop;
  if (focus) Array.from(target.children).find(b=>b.dataset.v===focus)?.focus({preventScroll:true});
}

function renderMealList(plan) {
  const need = plan.ingredients.filter(i=>!i.in_stock);
  const have = plan.ingredients.filter(i=>i.in_stock);
  const shared = plan.ingredients.filter(i=>i.dishes.length>1).map(i=>i.name);
  const left = plan.available - plan.total;
  $("mealCount").textContent = plan.selected.length ? `${plan.selected.length} 道菜 · 缺 ${need.length} 样` : "";
  if (!plan.selected.length) {
    $("mealList").innerHTML = `<div class="meal-start">${icon("bag")}<b>先选一道想吃的菜</b>
      <small>自动扣除可用库存。几道菜都缺鸡蛋时，清单只列一次。</small></div>`;
    return;
  }
  const lines = need.map(i=>`<li>${foodIcon(i.name)}<div><b>${esc(i.name)}</b> · ${esc(i.unit)}
     <small>${esc(i.dishes.join("、"))}</small></div><b>${money(i.price)}</b></li>`).join("");
  $("mealList").innerHTML = `${lines?`<ul class="meal-lines">${lines}</ul>`:'<p class="meal-ready">主料种类已齐，请核对实际余量。</p>'}
    ${have.length?`<div class="row meal-have"><small>库存已有</small>${have.map(i=>flag(i.name+(i.soon?" · 先用":""),i.soon?"gold":"sage")).join("")}</div>`:""}
    ${shared.length?`<small class="meal-share">多道菜共用${esc(shared.join("、"))}，请核对份量。</small>`:""}
    <div class="row space meal-total"><b>预计补货</b><strong>${money(plan.total)}</strong></div>
    <small class="${left<0?"bad":""}">近 7 天可用 ${money(plan.available)} · ${left<0?"超出 "+money(-left):"预计还剩 "+money(left)}</small>
    ${need.length?`<div class="row meal-actions">
      ${button("meal-copy","复制清单")}
      ${button("meal-draft",left<0?"保存超预算草案":"生成合并草案","","","bag")}
    </div>`:""}
    <small class="meal-note">每种缺料按一份模拟包装估价，不含基础调味品。请核对配料和包装标签。选菜不会扣库存或下单。</small>`;
}

async function refreshMeal(resetOnConflict=true) {
  const rev = ++meal.revision;
  meal.preview = null;
  mealHeader();
  $("mealBody").setAttribute("aria-busy","true");
  $("mealCount").textContent = "正在核对库存…";
  $("mealList").replaceChildren();
  try {
    const plan = await post("/advise/meal-plan",{...dated(),dish_names:meal.selected});
    if (rev!==meal.revision || !meal.open) return;
    meal.preview = plan;
    meal.selected = plan.selected;
    mealHeader();
    renderChoices(plan);
    renderMealList(plan);
  } catch (e) {
    if (rev!==meal.revision) return;
    if (resetOnConflict && meal.selected.length && [404,409].includes(e.status)) {
      meal.selected = [];
      $("mealChoices").replaceChildren();
      toast("可选菜谱已变化，请重新选菜。");
      return refreshMeal(false);
    }
    $("mealChoices").replaceChildren();
    $("mealCount").textContent = "";
    $("mealExpand").hidden = true;
    $("mealList").innerHTML = `<p class="bad">${esc(e.message)}</p>${button("meal-retry","重新读取")}`;
  } finally {
    if (rev===meal.revision) $("mealBody").removeAttribute("aria-busy");
  }
}

async function copyMeal(plan,need) {
  const text = [plan.selected.join("、"), ...need.map(i=>`□ ${i.name} · ${i.unit} · ${money(i.price)}（${i.dishes.join("、")}）`),
    "预计合计 "+money(plan.total),"每种缺料按一份模拟包装估价，请核对份量。"].join("\n");
  try {
    await navigator.clipboard.writeText(text);
    if (meal.preview===plan) toast("清单已复制。");
  } catch {
    if (meal.preview!==plan || modal.open || S.page!=="menu") return;
    openForm("复制采购清单",`<label for="mealText">请复制下方内容</label>
      <textarea id="mealText" rows="7" readonly>${esc(text)}</textarea>`,"",null,button("close","完成"));
    $("mealText").select();
  }
}

async function mealAction(action,name) {
  if (S.saving) return;
  switch (action) {
    case "meal-toggle":
      meal.open = !meal.open;
      if (!meal.open) {
        invalidateMeal();
        mealHeader();
        return;
      }
      return refreshMeal();
    case "meal-expand": return expandChoices(!$("mealChoices").classList.contains("expanded"));
    case "meal-retry": return refreshMeal();
    case "meal-clear":
      meal.selected = [];
      return refreshMeal();
    case "meal-add":
      meal.open = true;
      if (!meal.selected.includes(name)) meal.selected.push(name);
      $("meal").scrollIntoView({block:"start"});
      return refreshMeal();
    case "meal-pick":
      meal.selected = meal.selected.includes(name) ? meal.selected.filter(n=>n!==name) : [...meal.selected,name];
      return refreshMeal();
  }
  const plan = meal.preview;
  if (!plan) throw new Error("清单正在更新，请稍后再试。");
  const need = plan.ingredients.filter(i=>!i.in_stock);
  if (action==="meal-copy") return copyMeal(plan,need);
  if (action!=="meal-draft" || !need.length) return;
  const names = need.map(i=>i.name);
  const message = `${plan.selected.join("、")}需补${names.join("、")}，合计 ${money(plan.total)}。` +
    (plan.total>plan.available?"超出剩余预算，暂不能确认采购。":"") + "只生成模拟草案，确认采购需另一步操作。";
  return confirmAction("核对合并清单",message,"生成草案",async()=>{
    if (plan!==meal.preview) throw new Error("清单已经变化，请关闭并重新查看。");
    await post("/order/meal-draft",{...dated(),dish_names:plan.selected,expected_items:names,expected_total:plan.total});
    resetMeal();
    await changed("合并草案已保存。","orders");
  });
}
