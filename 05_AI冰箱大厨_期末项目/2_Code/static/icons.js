"use strict";
const icons = {
  fridge: '<rect x="5" y="2.5" width="14" height="19" rx="2.5"/><path d="M5 10h14M9 6v1m0 6v3"/>',
  chef: '<path d="M6 15a5 5 0 1 1 1-10 6 6 0 0 1 10 0 5 5 0 1 1 1 10v6H6zM6 17h12m-8-6v2m4-2v2"/>',
  bag: '<path d="M5 7h14l2 14H3L5 7zm4 2V6a3 3 0 0 1 6 0v3"/>',
  spark: '<path d="m10 3 2.1 6.2L18 11l-5.9 2L10 20l-2.2-7L2 11l5.8-1.8ZM19 2v5m-2.5-2.5h5M19 16v5m-2.5-2.5h5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 7 0 0 1 16 0"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4m8-4v4m-9 8h3m4 0h2"/>',
  down: '<path d="m6 9 6 6 6-6"/>', plus: '<path d="M5 12h14M12 5v14"/>',
  search: '<circle cx="10" cy="10" r="7"/><path d="m15.5 15.5 5 5"/>',
  refresh: '<path d="M20 10a8.4 8.4 0 1 0-1 7M20 4v6h-6"/>',
  arrow: '<path d="M4 12h16m-6-6 6 6-6 6"/>', right: '<path d="m9 6 6 6-6 6"/>',
  book: '<path d="M12 6Q9 3 3 4v15q6-1 9 2 3-3 9-2V4q-6-1-9 2v15"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/>',
  external: '<path d="M14 4h6v6m0-6L10 14m0-10H6q-2 0-2 2v12q0 2 2 2h12q2 0 2-2v-4"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  alert: '<path d="M10 4q2-3 4 0l8 15q1 2-2 2H4q-3 0-2-2zM12 9v4m0 4v.1"/>',
  check: '<path d="m4 12 5 5 11-11"/>',
  trash: '<path d="M3 6h18m-13 0 1-3h6l1 3m-11 0 1 15h12l1-15m-9 4v7m4-7v7"/>',
  camera: '<path d="m8 6 1-3h6l1 3h3q3 0 3 3v9q0 2-3 2H5q-3 0-3-3V9q0-3 3-3Z"/><circle cx="12" cy="13" r="4"/>',
  chart: '<path d="M4 20h16M6 16v-5m6 5V5m6 11V8"/>',
  leaf: '<path d="M5 17C-1 4 14 6 20 2c1 14-5 21-15 15ZM3 21 15 9"/>',
  edit: '<path d="m3 21 5-1L21 7l-4-4L4 16zM14 6l4 4"/>',
};
const icon = key => '<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">' + (icons[key] || '') + '</svg>';
document.querySelectorAll("[data-icon]").forEach(i => i.outerHTML = icon(i.dataset.icon));
const foodArt = {
  番茄:"🍅", 黄瓜:"🥒", 青椒:"🫑", 西兰花:"🥦", 土豆:"🥔", 胡萝卜:"🥕", 洋葱:"🧅", 蘑菇:"🍄",
  生菜:"🥬", 菠菜:"🥬", 苹果:"🍎", 柠檬:"🍋", 鸡蛋:"🥚", 牛奶:"🥛", 酸奶:"🥣", 奶酪:"🧀",
  黄油:"🧈", 猪肉:"🥩", 牛肉:"🥩", 鸡胸肉:"🍗", 虾:"🍤", 三文鱼:"🐟", 豆腐:'<svg viewBox="0 0 36 36" aria-hidden="true" stroke="#c49f70" stroke-linejoin="round"><path fill="#fffae4" d="M3 12 19 5 33 11 17 19Z"/><path fill="#f1d5a5" d="M3 12v13l14 7V19Z"/><path fill="#e7c18d" d="m17 19 16-8v13l-16 8z"/><path stroke="#7d9b4a" stroke-width="2" d="m12 12 3-1m4 2 2-1m0-3 2 1"/></svg>', 面包:"🍞", 米饭:"🍚", 酱油:"🫙", 花生酱:"🥜",
};
const foodIcon = name => '<span class="food-icon" aria-hidden="true">' + (foodArt[name] || "🍽️") + '</span>';
