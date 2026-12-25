/*
  Mini App: the customer's orders.

    list ──► order ──► payments, stages, products, 3D model, cutting map
      │        └─────► how to pay
      ├──► finished orders
      └──► contact

  Made for people who have never used a Mini App, so every page follows the same rules:
    - an order is always introduced by its number and what was ordered, the biggest text there is;
      its status is a detail under that, never the title;
    - at most one main button;
    - a card that opens something is raised and has a round arrow; a card that does not is flat;
    - the rest is one level deeper instead of further down;
    - no text under 16px, nothing to tap under 48px.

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

  var STALE = 30000; // ms after which coming back to a page asks the server again

  var listing = null; // last loaded list, kept so "back" is instant
  var loadedAt = 0;
  var orders = {}; // order id -> full order, as last loaded
  var cutmaps = {}; // order id -> cutting map, loaded once per visit

  // The pages the customer went through, the current one last: { draw, scroll }.
  var trail = [];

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

  // Replaces the page. Empty parts (null) are skipped.
  function show(parts) {
    app.replaceChildren.apply(app, parts.filter(Boolean));
  }

  function icon(name) {
    var node = svg("svg", { class: "icon", "aria-hidden": "true" });
    node.appendChild(svg("use", { href: "#i-" + name }));
    return node;
  }

  function button(cls, text, onClick, iconName) {
    var b = el("button", cls);
    b.type = "button";
    add(b, iconName ? icon(iconName) : null, el("span", null, text));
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

  function copyText(text, done, failed) {
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, byHand);
    else byHand();

    function byHand() {
      var field = el("textarea", "offscreen", text);
      field.readOnly = true;
      document.body.appendChild(field);
      field.select();
      var ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (e) {
        /* reported below */
      }
      field.remove();
      (ok ? done : failed)();
    }
  }

  function copyButton(text, what) {
    var b = button(
      "second",
      text,
      function () {
        function say(t) {
          b.lastChild.textContent = t;
          setTimeout(function () {
            b.lastChild.textContent = text;
          }, 2500);
        }
        copyText(
          what,
          function () {
            say("Nusxa olindi ✓");
          },
          function () {
            say("Nusxa olib bo'lmadi");
          }
        );
      },
      "copy"
    );
    return b;
  }

  function openExternal(url) {
    if (modern && tg.openLink) tg.openLink(url);
    else window.open(url, "_blank", "noopener");
  }

  function openInTelegram(url) {
    if (modern && tg.openTelegramLink) tg.openTelegramLink(url);
    else window.open(url, "_blank", "noopener");
  }

  // ───────── moving between pages ─────────

  function redraw(scroll) {
    if (tgBack) trail.length > 1 ? tgBack.show() : tgBack.hide();
    trail[trail.length - 1].draw();
    window.scrollTo(0, scroll);
  }

  function open(draw) {
    if (trail.length) trail[trail.length - 1].scroll = window.scrollY;
    trail.push({ draw: draw, scroll: 0 });
    redraw(0);
    // Screen readers start from the new page's heading.
    var h = app.querySelector("h1");
    if (h) h.focus({ preventScroll: true });
  }

  function goBack() {
    if (trail.length < 2) return;
    trail.pop();
    redraw(trail[trail.length - 1].scroll);
    if (isOpen(drawList) && Date.now() - loadedAt > STALE) loadList();
  }

  // True while `draw` is what the customer is looking at (an answer may come after they left).
  function isOpen(draw) {
    return trail.length > 0 && trail[trail.length - 1].draw === draw;
  }

  // ───────── building blocks ─────────

  function heading(text) {
    var h = el("h1", null, text);
    h.tabIndex = -1;
    return h;
  }

  function backButton() {
    return button("back", "Orqaga", goBack, "arrow-left");
  }

  // What was ordered. Before the workshop has entered that, the day it was ordered.
  function orderTitle(o) {
    return o.title || o.created_words + "da qabul qilingan";
  }

  // Small line above the title of a page that belongs to an order.
  function orderName(o) {
    return o.number + (o.title ? " · " + o.title : "");
  }

  // Top of every page but the first.
  function pageHead(title, over) {
    return add(el("header", "page-head"), backButton(), over ? el("div", "over", over) : null, heading(title));
  }

  // The one card that leads somewhere: icon, big heading, one or two short lines, round arrow.
  // Adapted from the clickable card of NHS.UK frontend (static/licenses.txt).
  function goCard(options) {
    var card = el("button", "card go" + (options.tone ? " " + options.tone : ""));
    card.type = "button";
    var text = add(el("span", "text"), el("span", "title", options.title));
    (options.lines || []).forEach(function (line) {
      if (line) text.appendChild(el("span", "line", line));
    });
    add(card, add(el("span", "round"), icon(options.icon)), text, add(el("span", "arrow"), icon("chevron-right")));
    card.addEventListener("click", options.open);
    return card;
  }

  // Several places to go from one card, one row each: icon, name, short note, arrow.
  function rows(title, items) {
    var card = add(el("section", "card rows"), title ? el("h2", null, title) : null);
    items.forEach(function (item) {
      if (!item) return;
      var row = el("button", "row");
      row.type = "button";
      add(row, icon(item.icon), add(el("span", "text"), el("span", "name", item.title), el("span", "line", item.line)), add(el("span", "more"), icon("chevron-right")));
      row.addEventListener("click", item.open);
      add(card, row);
    });
    return card;
  }

  function stack(items) {
    var box = el("div", "stack");
    items.forEach(function (item) {
      add(box, item);
    });
    return box;
  }

  function block(title) {
    return add(el("section", "card block"), title ? el("h2", null, title) : null);
  }

  // Name on the left, figure on the right.
  function pairs(rows) {
    var list = el("dl", "pairs");
    rows.forEach(function (r) {
      add(list, add(el("div", r[2] ? "strong" : null), el("dt", null, r[0]), el("dd", null, r[1])));
    });
    return list;
  }

  function stateScreen(title, text, buttonText, onClick) {
    var box = add(el("div", "state"), heading(title), el("p", null, text));
    if (buttonText) box.appendChild(button("main", buttonText, onClick));
    show([trail.length > 1 ? backButton() : null, box]);
  }

  // Our server's message, or our own when there was no answer (then `err` is the browser's
  // error, which has no `code` and whose text is English).
  function errorText(err) {
    return (err && err.code && err.message) || "Internet aloqasini tekshirib, qayta urinib ko'ring.";
  }

  function showError(err, retry) {
    if (err && err.code === "not_linked") {
      stateScreen("Raqam ulanmagan", err.message, "Yopish", function () {
        if (tg) tg.close();
      });
    } else if (err && err.code === "auth") {
      stateScreen("Telegram orqali oching", err.message || "Ilovani Telegram bot ichidan oching.");
    } else {
      stateScreen("Yuklab bo'lmadi", errorText(err), "Qayta urinish", retry);
    }
  }

  function showLoading() {
    show([el("div", "skeleton short"), el("div", "skeleton"), el("div", "skeleton")]);
  }

  // ───────── what an order looks like ─────────

  var LOOK = {
    draft: { icon: "clipboard-check" },
    technical_review: { icon: "pencil-ruler" },
    production: { icon: "hammer" },
    completed: { icon: "package-check" },
    delivered: { icon: "house" },
    cancelled: { icon: "x" },
  };

  function look(o) {
    return LOOK[o.status] || { icon: "info" };
  }

  // The single most useful fact about an order, for its card.
  function cardLine(o) {
    if (o.status === "completed") return "Olib ketish uchun bog'laning";
    if (o.status === "delivered" && o.owed > 0) return "To'lash qoldi: " + som(o.owed);
    if (o.active && o.deadline_words) return "Muddat: " + o.deadline_words;
    return null;
  }

  function statusTag(o) {
    return add(el("span", "tag"), icon(look(o).icon), el("span", null, o.status_text));
  }

  // One order in the list. Which order it is comes first. No "open" label on every card: it is
  // raised, it sinks when pressed, and it carries the same round arrow as every other way in.
  function orderCard(o) {
    var card = el("button", "card order");
    card.type = "button";
    card.dataset.status = o.status;
    var fact = cardLine(o);
    add(
      card,
      add(
        el("span", "about"),
        el("span", "number", o.number),
        el("span", "title", orderTitle(o)),
        add(el("span", "facts"), statusTag(o), fact ? el("span", o.status === "delivered" ? "fact-due" : "line", fact) : null)
      ),
      add(el("span", "arrow"), icon("chevron-right"))
    );
    card.addEventListener("click", function () {
      openOrder(o.id);
    });
    return card;
  }

  // ───────── list ─────────

  function drawList() {
    if (!listing) {
      showLoading();
      return;
    }
    var current = listing.orders.filter(function (o) {
      return !o.finished;
    });
    var finished = listing.orders.length - current.length;
    var left = listing.totals.left;

    var head = add(el("header", "list-head"), heading("Buyurtmalaringiz"));
    if (left > 0) {
      add(head, add(el("p", "owed", "To'lashingiz kerak: "), el("b", null, som(left))));
    }

    var cards = current.map(orderCard);
    if (!cards.length) {
      var none = finished ? "Hozir tayyorlanayotgan buyurtmangiz yo'q." : "Sizning raqamingizga rasmiylashtirilgan buyurtma hozircha yo'q.";
      cards.push(add(block(null), el("p", null, none)));
    }

    // Quieter cards under the orders: past orders, and a person to talk to.
    var more = [];
    if (finished) {
      more.push(
        goCard({ icon: "archive", tone: "quiet", title: "Tugallangan", lines: [finished + " ta buyurtma"], open: openFinished })
      );
    }
    if (hasContact()) {
      more.push(goCard({ icon: "phone", tone: "quiet", title: "Bog'lanish", lines: ["Savolingiz bo'lsa"], open: openContact }));
    }
    show([head, stack(cards), more.length ? stack(more) : null]);
  }

  function loadList() {
    api("api/orders")
      .then(function (data) {
        listing = data;
        loadedAt = Date.now();
        if (isOpen(drawList)) redraw(window.scrollY);
      })
      .catch(function (err) {
        // With a list already on the screen, a failed refresh is not worth an error page.
        if (isOpen(drawList) && (!listing || err.code === "not_linked" || err.code === "auth")) {
          showError(err, function () {
            showLoading();
            loadList();
          });
        }
      });
  }

  function openFinished() {
    open(function () {
      var done = listing.orders.filter(function (o) {
        return o.finished;
      });
      show([pageHead("Tugallangan"), stack(done.map(orderCard))]);
    });
  }

  // ───────── order ─────────

  function openOrder(id) {
    function draw() {
      if (orders[id]) drawOrder(orders[id]);
      else showLoading();
    }
    function load() {
      api("api/orders/" + id)
        .then(function (data) {
          orders[id] = data;
          if (isOpen(draw)) redraw(window.scrollY);
        })
        .catch(function (err) {
          if (isOpen(draw) && !orders[id]) {
            showError(err, function () {
              showLoading();
              load();
            });
          }
        });
    }
    draw.reload = load;
    open(draw);
    load();
  }

  function deadlineSentence(o) {
    if (!o.active || !o.deadline_words) return null;
    if (o.days_left < 0) return "Muddat " + o.deadline_words + " edi. Aniq sanani bilish uchun biz bilan bog'laning.";
    if (o.days_left === 0) return "Bugun tayyor bo'lishi kerak";
    return "Muddat: " + o.deadline_words;
  }

  // "Where is my furniture?"
  function statusCard(o) {
    var card = el("section", "card status");
    card.dataset.status = o.status;
    add(
      card,
      add(el("div", "now"), add(el("span", "round"), icon(look(o).icon)), add(el("div"), el("h2", null, o.status_text), el("p", null, o.hint)))
    );

    var at = -1;
    o.steps.forEach(function (s, i) {
      if (s.state !== "todo") at = i;
    });
    if (at >= 0) {
      var bar = el("div", "path");
      bar.setAttribute("role", "img");
      bar.setAttribute("aria-label", o.steps.length + " bosqichdan " + (at + 1) + "-bosqich");
      o.steps.forEach(function (s, i) {
        bar.appendChild(el("span", i <= at ? "on" : null));
      });
      card.appendChild(bar);
    }
    var when = deadlineSentence(o);
    return add(card, when ? add(el("p", "when"), o.days_left < 0 ? null : icon("calendar"), el("span", null, when)) : null);
  }

  // "What do I owe?" - one sum, and the one main button of the page.
  function moneyCard(o) {
    var card = el("section", "card money");
    function sum(label, value, note) {
      add(card, el("div", "label", label), el("div", "value", som(value)), note ? el("p", null, note) : null);
    }
    if (o.status === "cancelled") {
      if (!o.paid) return null;
      sum("Siz to'lagan summa", o.paid);
    } else if (o.amount === null) {
      add(card, el("div", "label", "Narxi hali belgilanmagan"));
    } else if (!o.confirmed) {
      sum("Narxi", o.amount, "Hali tasdiqlanmagan" + (o.paid ? ". To'langan: " + som(o.paid) : ""));
    } else if (o.owed > 0) {
      sum("To'lashingiz kerak", o.owed);
      if (listing.contact.can_pay) card.appendChild(button("main", "Qanday to'lash mumkin", openPay, "wallet"));
    } else {
      card.classList.add("paid");
      add(card, add(el("div", "all-paid"), icon("check"), el("span", null, "To'liq to'langan")));
    }
    return card;
  }

  function drawOrder(o) {
    function row(iconName, title, line, page) {
      return {
        icon: iconName,
        title: title,
        line: line,
        open: function () {
          page(o);
        },
      };
    }
    var n = paymentCount(o);
    show([
      add(el("header", "page-head order-head"), backButton(), heading(o.number), el("p", "title", orderTitle(o))),
      statusCard(o),
      moneyCard(o),
      rows("Buyurtma haqida", [
        row("wallet", "To'lovlar", n ? n + " ta to'lov" : "Hali to'lov yo'q", openPayments),
        row("list-checks", "Bosqichlar", "Ish qayergacha keldi", openStages),
        o.products.length ? row("armchair", "Mahsulotlar", o.products.length + " xil", openProducts) : null,
        o.link3d ? row("box", "3D model", "Mebelni har tomondan ko'rish", openModel) : null,
        o.has_cutmap ? row("grid-2x2", "Kesish xaritasi", "Ustalar uchun chizma", openCutmap) : null,
      ]),
      o.note ? add(block("Izoh"), el("p", "note", o.note)) : null,
      hasContact()
        ? stack([goCard({ icon: "phone", tone: "quiet", title: "Bog'lanish", lines: ["Savolingiz bo'lsa"], open: openContact })])
        : null,
    ]);
  }

  // ───────── everything else about an order ─────────

  function paymentCount(o) {
    return o.payments.length + (o.advance > 0 ? 1 : 0);
  }

  // Every receipt, oldest first, with what was still owed right after it.
  function payItem(label, method, amount, left) {
    var refund = amount < 0;
    var item = el("li");
    add(item, el("div", "sum" + (refund ? " off" : ""), (refund ? "−" : "") + som(Math.abs(amount))));
    add(item, el("div", null, label + (refund ? " · qaytarildi" : method ? " · " + method : "")));
    if (left !== null && left !== undefined) {
      add(item, el("div", "after", left > 0 ? "Shundan keyin qoldi: " + som(left) : "Shu bilan to'liq to'landi ✓"));
    }
    return item;
  }

  function openPayments(o) {
    open(function () {
      var total = block(null);
      var rows = [];
      if (o.amount !== null) rows.push(["Narxi", som(o.amount)]);
      rows.push(["To'langan", som(o.paid)]);
      if (o.deposit > 0 && o.deposit < o.paid) rows.push(["Shundan zaklad", som(o.deposit)]);
      if (o.owed > 0) rows.push(["Qoldi", som(o.owed), true]);
      total.appendChild(pairs(rows));

      var history = null;
      if (paymentCount(o)) {
        var list = el("ol", "pays");
        if (o.advance > 0) list.appendChild(payItem("Boshlang'ich to'lov", null, o.advance, o.advance_left));
        o.payments.forEach(function (p) {
          list.appendChild(payItem(p.date, p.method, p.amount, p.left));
        });
        history = add(block("Qachon, qancha to'langan"), list);
      }
      show([pageHead("To'lovlar", orderName(o)), total, history]);
    });
  }

  // One line of a checklist: done ✓, happening now, or still ahead.
  function step(state, text, note) {
    var li = el("li", state);
    var mark = add(el("span", "mark"), state === "done" ? icon("check") : null);
    return add(li, mark, add(el("div"), el("div", "what", text), note ? el("div", "note", note) : null));
  }

  function openStages(o) {
    open(function () {
      var card = block(null);
      if (o.status === "cancelled") {
        var rows = [];
        if (o.created) rows.push(["Qabul qilingan", o.created]);
        if (o.started) rows.push(["Ish boshlangan", o.started]);
        if (o.cancelled) rows.push(["Bekor qilingan", o.cancelled]);
        card.appendChild(pairs(rows));
      } else {
        var list = el("ol", "steps");
        o.steps.forEach(function (s) {
          var li = step(s.state, s.text, s.state === "current" ? "Hozir shu yerda" : s.date);
          // The workshop's own steps, inside the one they belong to and only while they matter.
          if (s.state === "current" && o.status === "production" && o.stages.length) {
            var inner = el("ol", "steps inner");
            o.stages.forEach(function (w) {
              var p = pct(w.done, w.total);
              inner.appendChild(step(p >= 100 ? "done" : p > 0 ? "current" : "todo", w.name, p > 0 && p < 100 ? p + "% tayyor" : null));
            });
            li.lastChild.appendChild(inner);
          }
          list.appendChild(li);
        });
        card.appendChild(list);
      }
      show([pageHead("Bosqichlar", orderName(o)), card]);
    });
  }

  function openProducts(o) {
    open(function () {
      var list = el("ul", "plain");
      o.products.forEach(function (p) {
        add(list, add(el("li"), el("span", null, p.name), p.count > 1 ? el("b", null, p.count + "\u00a0ta") : null));
      });
      show([pageHead("Mahsulotlar", orderName(o)), add(block(null), list)]);
    });
  }

  // A link to MES's public page, made to be passed on.
  function openModel(o) {
    open(function () {
      var share = "https://t.me/share/url?url=" + encodeURIComponent(o.link3d) + "&text=" + encodeURIComponent(o.number + " buyurtmasining 3D modeli");
      var card = add(
        block(null),
        el("p", null, "Mebelingizni barmog'ingiz bilan aylantirib, har tomondan ko'ring."),
        button(
          "main",
          "3D modelni ochish",
          function () {
            openExternal(o.link3d);
          },
          "box"
        ),
        button(
          "second",
          "Yaqinlarga yuborish",
          function () {
            openInTelegram(share);
          },
          "share-2"
        ),
        copyButton("Havoladan nusxa olish", o.link3d),
        el("p", "hint", "Havola ochiq: kimga yuborsangiz, u ham ko'ra oladi.")
      );
      show([pageHead("3D model", orderName(o)), card]);
    });
  }

  // ───────── the workshop: how to pay, how to reach it ─────────

  function hasContact() {
    var c = listing.contact;
    return !!(c.phone || c.telegram || c.address);
  }

  function place() {
    var c = listing.contact;
    var lines = el("div", "place");
    if (c.address) add(lines, add(el("p"), icon("map-pin"), el("span", null, c.address)));
    if (c.hours) add(lines, add(el("p"), icon("clock"), el("span", null, c.hours)));
    return lines.childNodes.length ? lines : null;
  }

  function openPay() {
    var c = listing.contact;
    open(function () {
      var card = null;
      if (c.card) {
        card = add(
          block("Karta orqali"),
          el("div", "big-number", c.card),
          c.card_holder ? el("p", null, c.card_holder) : null,
          copyButton("Karta raqamidan nusxa olish", c.card.replace(/\D/g, ""))
        );
      }
      show([
        pageHead("Qanday to'lash mumkin"),
        card,
        c.address ? add(block("Sexga kelib"), place()) : null,
        el("p", "after-page", "To'lovingiz qabul qilingach, bot sizga xabar yuboradi."),
      ]);
    });
  }

  function openContact() {
    var c = listing.contact;
    open(function () {
      var card = block(null);
      if (c.phone) {
        // A real link, not a script: Telegram and the phone decide how to dial it. The number is
        // also written out and can be copied, for Telegram versions that ignore such links.
        var call = add(el("a", "main"), icon("phone"), el("span", null, "Qo'ng'iroq qilish"));
        call.href = "tel:" + c.phone;
        add(card, el("div", "big-number", c.phone_text), call, copyButton("Raqamdan nusxa olish", c.phone));
      }
      if (c.telegram) {
        card.appendChild(
          button(
            c.phone ? "second" : "main",
            "Telegramda yozish",
            function () {
              openInTelegram("https://t.me/" + encodeURIComponent(c.telegram));
            },
            "send"
          )
        );
      }
      var where = place();
      show([pageHead("Bog'lanish"), card.childNodes.length ? card : null, where ? add(block(null), where) : null]);
    });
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

  function openCutmap(o) {
    open(function draw() {
      var body = el("div");
      show([pageHead("Kesish xaritasi", orderName(o)), body]);
      loadCutmap(o, body, draw);
    });
  }

  function loadCutmap(o, body, draw) {
    if (cutmaps[o.id]) {
      renderCutmap(cutmaps[o.id], body);
      return;
    }
    add(body, el("div", "skeleton"));
    api("api/orders/" + o.id + "/cutmap")
      .then(function (data) {
        cutmaps[o.id] = data;
        if (isOpen(draw)) renderCutmap(data, body);
      })
      .catch(function (err) {
        if (!isOpen(draw)) return;
        var again = button("main", "Qayta urinish", function () {
          body.replaceChildren();
          loadCutmap(o, body, draw);
        });
        body.replaceChildren(add(el("div", "state"), el("h2", null, "Yuklab bo'lmadi"), el("p", null, errorText(err)), again));
      });
  }

  function renderCutmap(data, body) {
    var materials = data.materials;
    if (!materials.length) {
      body.replaceChildren(
        add(el("div", "state"), el("h2", null, "Kesish xaritasi hali yo'q"), el("p", null, "Chizma tayyor bo'lgach shu yerda ko'rinadi."))
      );
      return;
    }
    var at = { material: 0, sheet: 0, zoom: false, list: false };

    function total(m) {
      return m.sheets.reduce(function (sum, s) {
        return sum + s.count;
      }, 0);
    }

    function draw() {
      var m = materials[at.material];
      var sheet = m.sheets[at.sheet];
      var parts = [];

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

      var card = block(materials.length > 1 ? null : m.name);
      var prev = button("turn", "‹", function () {
        at.sheet -= 1;
        draw();
      });
      var next = button("turn", "›", function () {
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

      var info = el("div", "picked", "Detal ustiga bosing: nomi va o'lchami chiqadi.");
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
        button("second", at.zoom ? "Kichraytirish" : "Kattalashtirish", function () {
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
      if (keys.length && !at.list) {
        parts.push(
          button("second", "Detallar ro'yxati", function () {
            at.list = true;
            draw();
          })
        );
      } else if (keys.length) {
        var list = el("ul", "plain");
        keys.forEach(function (key) {
          var g = groups[key];
          var name = (g.p.num === null ? "" : "№" + g.p.num + " · ") + g.p.name;
          var line = add(el("span"), el("span", null, name), el("span", "line", size(g.p) + " mm"));
          add(list, add(el("li"), line, g.n > 1 ? el("b", null, g.n + "\u00a0ta") : null));
        });
        parts.push(add(block("Shu listdagi detallar"), list));
      }

      body.replaceChildren.apply(body, parts);
    }

    draw();
  }

  // ───────── start ─────────

  // Light or dark as in Telegram, but in our own colours, Telegram's bar above the page included.
  function applyTheme() {
    if (!tg) return;
    if (tg.colorScheme) document.documentElement.setAttribute("data-theme", tg.colorScheme);
    var page = getComputedStyle(document.documentElement).getPropertyValue("--page").trim();
    if (tg.isVersionAtLeast && tg.isVersionAtLeast("6.9")) tg.setHeaderColor(page);
    if (modern) tg.setBackgroundColor(page);
    if (tg.isVersionAtLeast && tg.isVersionAtLeast("7.10")) tg.setBottomBarColor(page);
  }

  if (tg) {
    tg.ready();
    tg.expand();
    applyTheme();
    tg.onEvent("themeChanged", applyTheme);
    if (tgBack) tgBack.onClick(goBack);
  }

  // Nobody has to find a "refresh" button: coming back to the app shows fresh figures.
  document.addEventListener("visibilitychange", function () {
    if (document.hidden || Date.now() - loadedAt < STALE) return;
    loadList();
    var here = trail[trail.length - 1].draw;
    if (here.reload) here.reload();
  });

  // iPhones show the pressed state of a card only on pages that listen for touches.
  document.addEventListener("touchstart", function () {}, { passive: true });

  open(drawList);
  loadList();
})();
