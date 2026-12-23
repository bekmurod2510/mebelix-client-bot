/*
  Mini App: a list of the customer's orders, and one order in detail.

  The page proves who it is with Telegram's launch data (tg.initData), sent with every
  request; the server checks it and decides whose orders to return. Nothing here knows
  a phone number or a client id.

  The DOM is built with textContent only, so text coming from MES can never become markup.
*/
(function () {
  "use strict";

  var tg = window.Telegram && window.Telegram.WebApp;
  // Telegram's own Back button (in the app header) exists from Bot API 6.1.
  var tgBack = tg && tg.isVersionAtLeast && tg.isVersionAtLeast("6.1") ? tg.BackButton : null;
  var app = document.getElementById("app");
  var listing = null; // last loaded list, kept so "back" is instant
  var listScroll = 0;
  var loadedAt = 0;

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

  function badge(order) {
    var kind = order.status === "cancelled" ? "off" : order.active ? "" : "good";
    var mark = order.status === "cancelled" ? "✕" : order.active ? "" : "✓";
    var b = el("span", "badge" + (kind ? " " + kind : ""));
    return add(b, el("span", "mark", mark), el("span", null, order.status_text));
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

  function paymentRow(order) {
    if (order.amount === null || order.status === "cancelled") return null;
    var p = pct(order.paid, order.amount);
    return meterRow("To'lov", num(order.paid) + " / " + som(order.amount), p, p >= 100 ? "good" : "");
  }

  function deadlineText(order) {
    if (!order.deadline) return null;
    var t = "Muddat: " + order.deadline;
    if (order.days_left !== null && order.days_left !== undefined) {
      if (order.days_left < 0) t += " · " + -order.days_left + " kun o'tdi";
      else if (order.days_left === 0) t += " · bugun";
      else t += " · " + order.days_left + " kun qoldi";
    }
    return t;
  }

  function stateScreen(title, text, buttonText, onClick) {
    var box = add(el("div", "state"), el("div", "big", title), el("p", null, text));
    if (buttonText) {
      var b = el("button", "ghost", buttonText);
      b.type = "button";
      b.addEventListener("click", onClick);
      box.appendChild(b);
    }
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

  // ───────── list ─────────

  function tile(label, value, unit, note) {
    var t = el("div", "card tile");
    var v = el("div", "value", value);
    if (unit) v.appendChild(el("span", "unit", unit));
    return add(t, el("div", "label", label), v, note ? el("div", "note", note) : null);
  }

  function orderCard(order) {
    var card = el("button", "card order");
    card.type = "button";
    card.setAttribute("aria-label", order.number + ", " + order.status_text);
    add(card, add(el("div", "top"), el("span", "number", order.number), badge(order)));
    var meta = order.active ? deadlineText(order) : order.created ? "Qabul qilingan: " + order.created : null;
    if (meta) card.appendChild(el("div", "meta", meta));

    var meters = el("div", "meters");
    if (order.status === "production" && order.progress !== null) {
      meters.appendChild(meterRow("Tayyorlik", order.progress + "%", order.progress, order.progress >= 100 ? "good" : ""));
    }
    add(meters, paymentRow(order));
    if (meters.childNodes.length) card.appendChild(meters);

    card.addEventListener("click", function () {
      listScroll = window.scrollY;
      openOrder(order.id);
    });
    return card;
  }

  function renderList() {
    if (tgBack) tgBack.hide();
    var data = listing;

    var refresh = el("button", "ghost", "Yangilash");
    refresh.type = "button";
    refresh.addEventListener("click", function () {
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

    var totals = data.totals;
    var tiles = add(
      el("div", "tiles"),
      tile("Faol buyurtmalar", String(totals.active), null, "jami " + totals.count + " ta"),
      totals.left > 0
        ? tile("Umumiy qoldiq", num(totals.left), "so'm", "to'lanishi kerak")
        : tile("Umumiy qoldiq", "0", "so'm", "hammasi to'langan ✓")
    );

    var orders = el("div", "orders");
    data.orders.forEach(function (o) {
      orders.appendChild(orderCard(o));
    });
    show(header, tiles, el("div", "list-title", "Buyurtmalar"), orders);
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

  // ───────── detail ─────────

  function backButton(extraClass, text) {
    var b = el("button", "back" + (extraClass ? " " + extraClass : ""), text);
    b.type = "button";
    b.addEventListener("click", function () {
      loadList(false);
    });
    return b;
  }

  function section(title) {
    var s = el("div", "card section");
    s.appendChild(el("h2", null, title));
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

  function renderOrder(o) {
    if (tgBack) tgBack.show();
    var parts = [backButton("", "←  Orqaga")];

    var meta = [];
    if (o.created) meta.push("Qabul qilingan: " + o.created);
    if (o.status === "cancelled" && o.cancelled) meta.push("Bekor qilingan: " + o.cancelled);
    else if (o.delivered) meta.push("Topshirilgan: " + o.delivered);
    else if (deadlineText(o)) meta.push(deadlineText(o));
    parts.push(add(el("div", "detail-head"), el("h1", null, o.number), badge(o), el("div", "meta", meta.join(" · "))));

    // Money: what is still owed leads, the breakdown follows
    if (o.amount !== null) {
      var hero = el("div", "card section hero");
      if (o.status === "cancelled") {
        add(hero, el("div", "label", "To'langan"), add(el("div", "value", num(o.paid)), el("span", "unit", "so'm")));
      } else if (o.left > 0) {
        add(hero, el("div", "label", "To'lanishi kerak"), add(el("div", "value", num(o.left)), el("span", "unit", "so'm")));
      } else {
        add(hero, el("div", "label", "To'lov holati"), el("div", "ok", "✓ To'liq to'langan"));
      }
      add(hero, add(el("div", "meters"), paymentRow(o)));
      var money = [
        ["Buyurtma summasi", som(o.amount)],
        ["To'langan", som(o.paid)],
      ];
      if (o.deposit > 0) money.push(["shundan ish boshlanguncha (zaklad)", som(o.deposit)]);
      hero.appendChild(table(money));
      parts.push(hero);
    }

    if (o.status !== "cancelled") {
      var path = section("Buyurtma yo'li");
      var steps = el("ol", "steps");
      o.steps.forEach(function (s) {
        var li = el("li", s.state);
        var label = el("span", null, s.text);
        if (s.state === "current") label.appendChild(el("span", "here", "  — hozir shu yerda"));
        add(li, el("span", "dot", s.state === "done" ? "✓" : ""), label);
        steps.appendChild(li);
      });
      parts.push(add(path, steps));
    }

    if (o.stages.length) {
      var prod = section("Ishlab chiqarish bosqichlari");
      var meters = el("div", "meters");
      o.stages.forEach(function (s) {
        var p = pct(s.done, s.total);
        meters.appendChild(meterRow(s.name, p + "%", p, p >= 100 ? "good" : "", s.done + " / " + s.total + " ta"));
      });
      parts.push(add(prod, meters));
    }

    var history = [];
    if (o.advance > 0) history.push(["Boshlang'ich to'lov", som(o.advance)]);
    o.payments.forEach(function (p) {
      history.push([p.date + (p.amount < 0 ? " · qaytarildi" : ""), (p.amount < 0 ? "−" : "") + som(Math.abs(p.amount))]);
    });
    if (history.length) parts.push(add(section("To'lovlar tarixi"), table(history, true)));

    if (o.products.length) {
      var rows = o.products.map(function (p) {
        return [p.name, p.count > 1 ? p.count + " ta" : ""];
      });
      parts.push(add(section("Mahsulotlar"), table(rows, true)));
    }

    parts.push(backButton("wide", "←  Buyurtmalar ro'yxatiga qaytish"));
    show.apply(null, parts);
    window.scrollTo(0, 0);
  }

  function openOrder(id) {
    showLoading();
    if (tgBack) tgBack.show();
    api("api/orders/" + id)
      .then(renderOrder)
      .catch(function (err) {
        showError(err, function () {
          openOrder(id);
        });
      });
  }

  // ───────── start ─────────

  function applyTheme() {
    if (tg && tg.colorScheme) document.documentElement.setAttribute("data-theme", tg.colorScheme);
  }

  if (tg) {
    tg.ready();
    tg.expand();
    applyTheme();
    tg.onEvent("themeChanged", applyTheme);
    if (tgBack) {
      tgBack.onClick(function () {
        loadList(false);
      });
    }
  }

  // Coming back to the app after a while: show fresh numbers.
  document.addEventListener("visibilitychange", function () {
    var onList = !!document.querySelector(".orders");
    if (!document.hidden && onList && Date.now() - loadedAt > 60000) loadList(true);
  });

  loadList(true);
})();
