/*
  Mini App: the customer's orders.

    list ──► order ──► one page per subject: payments, stages, products, cutting map, 3D model

  The list keeps finished orders (delivered or cancelled) in a section that is closed until the
  customer opens it. An order opens as a short overview with a menu; each subject then has a
  page of its own, so nothing is buried at the bottom of one long scroll.

  The page proves who it is with Telegram's launch data (tg.initData), sent with every
  request; the server checks it and decides whose orders to return. Nothing here knows
  a phone number or a client id.

  The DOM is built with textContent only, so text coming from MES can never become markup.
*/
(function () {
  "use strict";

  var tg = window.Telegram && window.Telegram.WebApp;
  // Telegram's own Back button (in the app header) exists from Bot API 6.1.
  var modern = !!(tg && tg.isVersionAtLeast && tg.isVersionAtLeast("6.1"));
  var tgBack = modern ? tg.BackButton : null;
  var app = document.getElementById("app");
  var listing = null; // last loaded list, kept so "back" is instant
  var listScroll = 0;
  var loadedAt = 0;
  var finishedOpen = false; // the "Tugallangan" section stays as the customer left it
  var order = null; // the order that is open, kept while moving between its pages
  var page = null; // which of its pages is shown; null = the order's overview
  var cutmaps = {}; // order id -> cutting map, loaded once per visit

  // ───────── helpers ─────────

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }

  function show() {
    app.replaceChildren.apply(app, arguments);
  }

  function button(cls, text, onClick) {
    var b = el("button", cls, text);
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function num(n) {
    // 36400000 -> "36 400 000" (non-breaking spaces, so a sum never wraps mid-number)
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
  }

  function som(n) {
    return n === null || n === undefined ? "—" : num(n) + "\u00a0so'm";
  }

  function pct(part, whole) {
    if (!whole) return 0;
    return Math.max(0, Math.min(100, Math.floor((part * 100) / whole)));
  }

  function api(path) {
    return fetch(path, { headers: { Authorization: "tma " + ((tg && tg.initData) || "") } }).then(function (r) {
      return r
        .json()
        .catch(function () {
          return {};
        })
        .then(function (body) {
          if (!r.ok) throw { code: body.error || "http", message: body.message };
          return body;
        });
    });
  }

  // ───────── building blocks ─────────

  function badge(o) {
    var kind = o.status === "cancelled" ? "off" : o.active ? "" : "good";
    var mark = o.status === "cancelled" ? "✕" : o.active ? "" : "✓";
    var b = el("span", "badge" + (kind ? " " + kind : ""));
    return add(b, el("span", "mark", mark), el("span", null, o.status_text));
  }

  // One meter row: name, figure, bar. `kind` is "" (in progress), "good" (complete) or "off".
  function meterRow(name, figure, percent, kind, hint) {
    var row = el("div", "meter-row");
    var line = add(el("div", "line"), el("span", "name", name), el("span", "figure", figure));
    var bar = el("div", "meter" + (kind ? " " + kind : ""));
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", "100");
    bar.setAttribute("aria-valuenow", String(percent));
    bar.setAttribute("aria-label", name + ": " + figure);
    if (hint) row.title = hint;
    var fill = el("div", "fill");
    fill.style.width = percent + "%";
    return add(row, line, add(bar, fill));
  }

  function paymentRow(o) {
    if (o.amount === null || o.status === "cancelled") return null;
    var p = pct(o.paid, o.amount);
    return meterRow("To'lov", num(o.paid) + " / " + som(o.amount), p, p >= 100 ? "good" : "");
  }

  function deadlineText(o) {
    if (!o.deadline) return null;
    var t = "Muddat: " + o.deadline;
    if (o.days_left !== null && o.days_left !== undefined) {
      if (o.days_left < 0) t += " · " + -o.days_left + " kun o'tdi";
      else if (o.days_left === 0) t += " · bugun";
      else t += " · " + o.days_left + " kun qoldi";
    }
    return t;
  }

  function stateScreen(title, text, buttonText, onClick) {
    var box = add(el("div", "state"), el("div", "big", title), el("p", null, text));
    if (buttonText) box.appendChild(button("ghost", buttonText, onClick));
    show(box);
  }

  function showError(err, retry) {
    if (err && err.code === "not_linked") {
      stateScreen("Raqam ulanmagan", err.message, "Yopish", function () {
        if (tg) tg.close();
      });
    } else if (err && err.code === "auth") {
      stateScreen("Telegram orqali oching", err.message || "Ilovani Telegram bot ichidan oching.");
    } else {
      stateScreen(
        "Yuklab bo'lmadi",
        (err && err.message) || "Internet aloqasini tekshirib, qayta urinib ko'ring.",
        "Qayta urinish",
        retry
      );
    }
  }

  function showLoading() {
    show(el("div", "skeleton short"), el("div", "skeleton"), el("div", "skeleton"), el("div", "skeleton"));
  }

  function section(title) {
    var s = el("div", "card section");
    if (title) s.appendChild(el("h2", null, title));
    return s;
  }

  function table(rows, plain) {
    var t = el("table", "rows" + (plain ? " plain" : ""));
    var body = el("tbody");
    rows.forEach(function (r) {
      add(body, add(el("tr"), el("td", null, r[0]), el("td", null, r[1])));
    });
    return add(t, body);
  }

  // ───────── list ─────────

  function tile(label, value, unit, note) {
    var t = el("div", "card tile");
    var v = el("div", "value", value);
    if (unit) v.appendChild(el("span", "unit", unit));
    return add(t, el("div", "label", label), v, note ? el("div", "note", note) : null);
  }

  function orderCard(o) {
    var card = el("button", "card order");
    card.type = "button";
    card.setAttribute("aria-label", o.number + ", " + o.status_text);
    add(card, add(el("div", "top"), el("span", "number", o.number), badge(o)));
    var meta = o.active ? deadlineText(o) : o.created ? "Qabul qilingan: " + o.created : null;
    if (meta) card.appendChild(el("div", "meta", meta));

    var meters = el("div", "meters");
    if (o.status === "production" && o.progress !== null) {
      meters.appendChild(meterRow("Tayyorlik", o.progress + "%", o.progress, o.progress >= 100 ? "good" : ""));
    }
    add(meters, paymentRow(o));
    if (meters.childNodes.length) card.appendChild(meters);

    card.addEventListener("click", function () {
      listScroll = window.scrollY;
      openOrder(o.id);
    });
    return card;
  }

  function cards(orders) {
    var box = el("div", "orders");
    orders.forEach(function (o) {
      box.appendChild(orderCard(o));
    });
    return box;
  }

  function renderList() {
    order = null;
    page = null;
    if (tgBack) tgBack.hide();
    var data = listing;

    var refresh = button("ghost", "Yangilash", function () {
      loadList(true);
    });
    var title = add(el("div"), el("div", "hello", "Assalomu alaykum"), el("h1", null, data.full_name || "Buyurtmalarim"));
    var header = add(el("div", "header"), title, refresh);

    if (!data.orders.length) {
      show(
        header,
        add(
          el("div", "state"),
          el("div", "big", "Buyurtmalar yo'q"),
          el("p", null, "Sizning raqamingizga rasmiylashtirilgan buyurtma hozircha yo'q.")
        )
      );
      return;
    }

    var current = data.orders.filter(function (o) {
      return !o.finished;
    });
    var finished = data.orders.filter(function (o) {
      return o.finished;
    });

    var totals = data.totals;
    var tiles = add(
      el("div", "tiles"),
      tile("Faol buyurtmalar", String(current.length), null, "jami " + totals.count + " ta"),
      totals.left > 0
        ? tile("Umumiy qoldiq", num(totals.left), "so'm", "to'lanishi kerak")
        : tile("Umumiy qoldiq", "0", "so'm", "hammasi to'langan ✓")
    );

    var parts = [header, tiles, el("div", "list-title", "Faol buyurtmalar")];
    parts.push(current.length ? cards(current) : el("p", "empty", "Hozir faol buyurtmangiz yo'q."));

    if (finished.length) {
      // Closed until asked for: finished orders are history, not something to act on.
      var toggle = el("button", "fold");
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", String(finishedOpen));
      add(
        toggle,
        el("span", null, "Tugallangan buyurtmalar"),
        el("span", "count", String(finished.length)),
        el("span", "chev", finishedOpen ? "▾" : "▸")
      );
      toggle.addEventListener("click", function () {
        finishedOpen = !finishedOpen;
        listScroll = window.scrollY;
        renderList();
      });
      parts.push(toggle);
      if (finishedOpen) parts.push(cards(finished));
    }
    show.apply(null, parts);
    window.scrollTo(0, listScroll);
  }

  function loadList(force) {
    if (listing && !force) {
      renderList();
      return;
    }
    if (!listing) showLoading();
    api("api/orders")
      .then(function (data) {
        listing = data;
        loadedAt = Date.now();
        renderList();
      })
      .catch(function (err) {
        showError(err, function () {
          loadList(true);
        });
      });
  }

  // ───────── order: overview with a menu ─────────

  function backButton(text, onClick) {
    return button("back", text, onClick);
  }

  // What is still owed leads; `full` adds the breakdown (on the payments page).
  function moneyCard(o, full) {
    if (o.amount === null) return null;
    var hero = el("div", "card section hero");
    if (o.status === "cancelled") {
      add(hero, el("div", "label", "To'langan"), add(el("div", "value", num(o.paid)), el("span", "unit", "so'm")));
    } else if (o.left > 0) {
      add(hero, el("div", "label", "To'lanishi kerak"), add(el("div", "value", num(o.left)), el("span", "unit", "so'm")));
    } else {
      add(hero, el("div", "label", "To'lov holati"), el("div", "ok", "✓ To'liq to'langan"));
    }
    add(hero, add(el("div", "meters"), paymentRow(o)));
    if (full) {
      var money = [
        ["Buyurtma summasi", som(o.amount)],
        ["To'langan", som(o.paid)],
      ];
      if (o.deposit > 0) money.push(["shundan ish boshlanguncha (zaklad)", som(o.deposit)]);
      hero.appendChild(table(money));
    }
    return hero;
  }

  function menuRow(title, note, target) {
    var row = el("button", "menu-row");
    row.type = "button";
    add(row, add(el("span", "text"), el("span", "title", title), el("span", "note", note)), el("span", "chev", "›"));
    row.addEventListener("click", function () {
      openPage(target);
    });
    return row;
  }

  function paymentCount(o) {
    return o.payments.length + (o.advance > 0 ? 1 : 0);
  }

  function renderOrder() {
    var o = order;
    page = null;
    if (tgBack) tgBack.show();
    var parts = [
      backButton("←  Buyurtmalar", function () {
        loadList(false);
      }),
    ];

    var meta = [];
    if (o.created) meta.push("Qabul qilingan: " + o.created);
    if (o.status === "cancelled" && o.cancelled) meta.push("Bekor qilingan: " + o.cancelled);
    else if (o.delivered) meta.push("Topshirilgan: " + o.delivered);
    else if (deadlineText(o)) meta.push(deadlineText(o));
    parts.push(add(el("div", "detail-head"), el("h1", null, o.number), badge(o), el("div", "meta", meta.join(" · "))));

    if (o.note) parts.push(add(section("Izoh"), el("p", "note-text", o.note)));
    parts.push(moneyCard(o, false));

    var menu = el("div", "card section menu");
    var n = paymentCount(o);
    menu.appendChild(menuRow("To'lovlar", n ? n + " ta to'lov · " + som(o.paid) : "Hali to'lov qilinmagan", "payments"));
    var stage = o.status_text + (o.status === "production" && o.progress !== null ? " · " + o.progress + "%" : "");
    menu.appendChild(menuRow("Bosqichlar", stage, "stages"));
    if (o.products.length) menu.appendChild(menuRow("Mahsulotlar", o.products.length + " ta mahsulot", "products"));
    if (o.has_cutmap) menu.appendChild(menuRow("Kesish xaritasi", "Kroy: detallar listlarda qanday joylashgani", "cutmap"));
    if (o.link3d) menu.appendChild(menuRow("3D model", "Havola orqali ko'rish va ulashish", "model"));
    parts.push(menu);

    show.apply(
      null,
      parts.filter(function (p) {
        return p;
      })
    );
    window.scrollTo(0, 0);
  }

  function openOrder(id) {
    showLoading();
    if (tgBack) tgBack.show();
    api("api/orders/" + id)
      .then(function (data) {
        order = data;
        renderOrder();
      })
      .catch(function (err) {
        showError(err, function () {
          openOrder(id);
        });
      });
  }

  // ───────── order pages ─────────

  var PAGES = {
    payments: ["To'lovlar", pagePayments],
    stages: ["Bosqichlar", pageStages],
    products: ["Mahsulotlar", pageProducts],
    cutmap: ["Kesish xaritasi", pageCutmap],
    model: ["3D model", pageModel],
  };

  function openPage(name) {
    page = name;
    var head = add(
      el("div", "page-head"),
      backButton("←  " + order.number, renderOrder),
      el("h1", null, PAGES[name][0])
    );
    var body = el("div", "page-body");
    show(head, body);
    window.scrollTo(0, 0);
    PAGES[name][1](order, body);
  }

  // Every receipt, oldest first, with what was still owed right after it.
  function payItem(label, method, amount, left) {
    var refund = amount < 0;
    var when = add(el("span", "when"), el("span", null, label));
    if (refund) when.appendChild(el("span", "chip off", "Qaytarildi"));
    else if (method) when.appendChild(el("span", "chip", method));
    var item = add(
      el("li", "pay"),
      add(el("div", "line"), when, el("span", "sum", (refund ? "−" : "+") + som(Math.abs(amount))))
    );
    if (left !== null && left !== undefined) {
      item.appendChild(el("div", "after", left > 0 ? "Shundan keyin qoldi: " + som(left) : "To'liq to'landi ✓"));
    }
    return item;
  }

  function pagePayments(o, body) {
    add(body, moneyCard(o, true));
    var history = section("To'lovlar tarixi");
    var n = paymentCount(o);
    if (!n) {
      history.appendChild(el("p", "empty", "Hali to'lov qilinmagan."));
    } else {
      var list = el("ol", "pays");
      if (o.advance > 0) list.appendChild(payItem("Boshlang'ich to'lov", null, o.advance, o.advance_left));
      o.payments.forEach(function (p) {
        list.appendChild(payItem(p.date, p.method, p.amount, p.left));
      });
      history.appendChild(list);
    }
    body.appendChild(history);
  }

  function pageStages(o, body) {
    if (o.status === "cancelled") {
      var off = section("Buyurtma bekor qilingan");
      var rows = [];
      if (o.created) rows.push(["Qabul qilingan", o.created]);
      if (o.started) rows.push(["Ish boshlangan", o.started]);
      if (o.cancelled) rows.push(["Bekor qilingan", o.cancelled]);
      body.appendChild(add(off, table(rows)));
    } else {
      var path = section("Buyurtma yo'li");
      var steps = el("ol", "steps");
      o.steps.forEach(function (s) {
        var li = el("li", s.state);
        var label = el("span", "what", s.text);
        if (s.state === "current") label.appendChild(el("span", "here", "  — hozir shu yerda"));
        add(li, el("span", "dot", s.state === "done" ? "✓" : ""), label, s.date ? el("span", "date", s.date) : null);
        steps.appendChild(li);
      });
      body.appendChild(add(path, steps));
    }

    var prod = section("Ishlab chiqarish bosqichlari");
    if (o.stages.length) {
      var meters = el("div", "meters");
      o.stages.forEach(function (s) {
        var p = pct(s.done, s.total);
        meters.appendChild(meterRow(s.name, p + "%", p, p >= 100 ? "good" : "", s.done + " / " + s.total + " ta"));
      });
      prod.appendChild(meters);
    } else {
      prod.appendChild(el("p", "empty", "Ishlab chiqarish boshlangach, har bir bosqich shu yerda ko'rinadi."));
    }
    body.appendChild(prod);
  }

  function pageProducts(o, body) {
    var rows = o.products.map(function (p) {
      return [p.name, p.count > 1 ? p.count + " ta" : ""];
    });
    body.appendChild(add(section(null), table(rows, true)));
  }

  // ───────── cutting map (kroy) ─────────

  var SVG = "http://www.w3.org/2000/svg";

  function svg(tag, attrs, text) {
    var node = document.createElementNS(SVG, tag);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function size(p) {
    return num(p.w) + " × " + num(p.h);
  }

  // One sheet to scale: the board, then every part as a rectangle with its number.
  // Sizes are millimetres, the same units MES uses, so the drawing needs no conversion.
  function drawSheet(sheet, onPick) {
    var root = svg("svg", { viewBox: "0 0 " + sheet.length + " " + sheet.width, class: "sheet", role: "img" });
    root.setAttribute("aria-label", "List " + num(sheet.length) + " × " + num(sheet.width) + " mm");
    root.appendChild(svg("rect", { x: 0, y: 0, width: sheet.length, height: sheet.width, class: "board" }));
    sheet.parts.forEach(function (p) {
      var g = svg("g", { class: p.waste ? "cell waste" : "cell" });
      g.appendChild(svg("rect", { x: p.x, y: p.y, width: p.w, height: p.h }));
      if (!p.waste) {
        // Text runs along the longer side, so a tall narrow part still gets its number.
        var flat = p.w >= p.h;
        var along = flat ? p.w : p.h;
        var across = flat ? p.h : p.w;
        var cx = p.x + p.w / 2;
        var cy = p.y + p.h / 2;
        var turn = flat ? null : "rotate(-90 " + cx + " " + cy + ")";
        var label = p.num === null ? "" : String(p.num);
        var big = Math.max(56, Math.min(110, across * 0.42));
        var withSize = across >= 250 && along >= 430;
        if (label && across >= 64 && along >= label.length * big * 0.62) {
          var t = svg("text", { x: cx, y: withSize ? cy - 34 : cy, "font-size": big, class: "num" }, label);
          if (turn) t.setAttribute("transform", turn);
          g.appendChild(t);
        }
        if (withSize) {
          var s = svg("text", { x: cx, y: cy + (label ? 62 : 0), "font-size": 62, class: "dim" }, size(p));
          if (turn) s.setAttribute("transform", turn);
          g.appendChild(s);
        }
        g.addEventListener("click", function () {
          onPick(p, g);
        });
      }
      root.appendChild(g);
    });
    return root;
  }

  function pageCutmap(o, body) {
    var known = cutmaps[o.id];
    if (known) {
      renderCutmap(known, body);
      return;
    }
    add(body, el("div", "skeleton"), el("div", "skeleton"));
    api("api/orders/" + o.id + "/cutmap")
      .then(function (data) {
        cutmaps[o.id] = data;
        // The customer may have left this page while it loaded.
        if (order && order.id === o.id && page === "cutmap") renderCutmap(data, body);
      })
      .catch(function (err) {
        if (!(order && order.id === o.id && page === "cutmap")) return;
        body.replaceChildren(
          add(
            el("div", "state"),
            el("div", "big", "Yuklab bo'lmadi"),
            el("p", null, (err && err.message) || "Internet aloqasini tekshirib, qayta urinib ko'ring."),
            button("ghost", "Qayta urinish", function () {
              body.replaceChildren();
              pageCutmap(o, body);
            })
          )
        );
      });
  }

  function renderCutmap(data, body) {
    var materials = data.materials;
    if (!materials.length) {
      body.replaceChildren(
        add(el("div", "state"), el("div", "big", "Kesish xaritasi hali yo'q"), el("p", null, "Texnolog loyihani tayyorlagach shu yerda ko'rinadi."))
      );
      return;
    }
    var at = { material: 0, sheet: 0, zoom: false };

    function total(m) {
      return m.sheets.reduce(function (sum, s) {
        return sum + s.count;
      }, 0);
    }

    function draw() {
      var m = materials[at.material];
      var sheet = m.sheets[at.sheet];
      var parts = [];

      var all = materials.reduce(function (sum, x) {
        return sum + total(x);
      }, 0);
      parts.push(el("p", "lead", materials.length + " xil material · jami " + all + " ta list"));

      if (materials.length > 1) {
        var chips = el("div", "picks");
        materials.forEach(function (x, i) {
          var b = button("pick" + (i === at.material ? " on" : ""), x.name, function () {
            at.material = i;
            at.sheet = 0;
            draw();
          });
          b.setAttribute("aria-pressed", String(i === at.material));
          chips.appendChild(add(b, el("span", "count", String(total(x)))));
        });
        parts.push(chips);
      }

      var card = section(materials.length > 1 ? null : m.name);
      var prev = button("step", "‹", function () {
        at.sheet -= 1;
        draw();
      });
      var next = button("step", "›", function () {
        at.sheet += 1;
        draw();
      });
      prev.disabled = at.sheet === 0;
      next.disabled = at.sheet === m.sheets.length - 1;
      prev.setAttribute("aria-label", "Oldingi list");
      next.setAttribute("aria-label", "Keyingi list");
      var where = add(
        el("div", "where"),
        el("div", "title", "List " + (at.sheet + 1) + " / " + m.sheets.length),
        el("div", "note", num(sheet.length) + " × " + num(sheet.width) + " mm" + (sheet.count > 1 ? " · shunday " + sheet.count + " ta list" : ""))
      );
      card.appendChild(add(el("div", "pager"), prev, where, next));

      var info = el("div", "picked", "Detal ustiga bosing — nomi va o'lchami chiqadi.");
      var chosen = null;
      var frame = el("div", "sheet-frame" + (at.zoom ? " zoom" : ""));
      frame.appendChild(
        drawSheet(sheet, function (p, node) {
          if (chosen) chosen.classList.remove("on");
          chosen = node;
          node.classList.add("on");
          info.replaceChildren(
            el("b", null, (p.num === null ? "" : "№" + p.num + " · ") + p.name),
            el("span", null, size(p) + " mm" + (p.rot ? " · listda burilgan" : ""))
          );
        })
      );
      add(
        card,
        frame,
        info,
        button("ghost wide", at.zoom ? "Kichraytirish" : "Kattalashtirish", function () {
          at.zoom = !at.zoom;
          draw();
        })
      );
      parts.push(card);

      // The same parts as a list: small ones are hard to hit on a phone.
      var groups = {};
      var keys = [];
      sheet.parts.forEach(function (p) {
        if (p.waste) return;
        var key = p.num + "|" + p.name + "|" + p.w + "|" + p.h;
        if (!groups[key]) {
          groups[key] = { p: p, n: 0 };
          keys.push(key);
        }
        groups[key].n += 1;
      });
      var rows = keys.map(function (key) {
        var g = groups[key];
        return [(g.p.num === null ? "" : "№" + g.p.num + " · ") + g.p.name, size(g.p) + (g.n > 1 ? " · " + g.n + " ta" : "")];
      });
      if (rows.length) parts.push(add(section("Shu listdagi detallar"), table(rows, true)));

      body.replaceChildren.apply(body, parts);
    }

    draw();
  }

  // ───────── 3D model: a link to MES's public page, made to be passed on ─────────

  function openExternal(url) {
    if (modern && tg.openLink) tg.openLink(url);
    else window.open(url, "_blank", "noopener");
  }

  function pageModel(o, body) {
    var url = o.link3d;
    var box = section(null);
    box.appendChild(el("p", "lead", "Mebelingizning 3D modelini brauzerda har tomondan aylantirib ko'rishingiz mumkin."));

    box.appendChild(
      button("primary", "3D modelni ochish", function () {
        openExternal(url);
      })
    );
    box.appendChild(
      button("ghost wide", "Ulashish", function () {
        var share =
          "https://t.me/share/url?url=" + encodeURIComponent(url) + "&text=" + encodeURIComponent(o.number + " buyurtmasining 3D modeli");
        if (modern && tg.openTelegramLink) tg.openTelegramLink(share);
        else window.open(share, "_blank", "noopener");
      })
    );

    var field = el("input", "link");
    field.type = "text";
    field.readOnly = true;
    field.value = url;
    field.setAttribute("aria-label", "3D model havolasi");
    var copy = button("ghost wide", "Havoladan nusxa olish", function () {
      function done() {
        copy.textContent = "Nusxa olindi ✓";
        setTimeout(function () {
          copy.textContent = "Havoladan nusxa olish";
        }, 2000);
      }
      function byHand() {
        field.focus();
        field.select();
        try {
          if (document.execCommand("copy")) done();
        } catch (e) {
          /* the address stays selected: the customer can copy it by hand */
        }
      }
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(done, byHand);
      else byHand();
    });
    add(box, copy, field);
    box.appendChild(
      el("p", "hint", "Havola ochiq: kimga yuborsangiz, u ham kirish so'ralmasdan ko'ra oladi. Oila a'zolaringizga yoki ustaga yuborishingiz mumkin.")
    );
    body.appendChild(box);
  }

  // ───────── start ─────────

  function goBack() {
    if (order && page) renderOrder();
    else loadList(false);
  }

  function applyTheme() {
    if (tg && tg.colorScheme) document.documentElement.setAttribute("data-theme", tg.colorScheme);
  }

  if (tg) {
    tg.ready();
    tg.expand();
    applyTheme();
    tg.onEvent("themeChanged", applyTheme);
    if (tgBack) tgBack.onClick(goBack);
  }

  // Coming back to the app after a while: show fresh numbers.
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden && !order && listing && Date.now() - loadedAt > 60000) loadList(true);
  });

  loadList(true);
})();
