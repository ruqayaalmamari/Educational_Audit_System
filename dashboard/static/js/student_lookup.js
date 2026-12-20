/*
 * البحث في كشف الطلبة وتعبئة بيانات الطالب تلقائيًا.
 * الحقول: data-stu="name" | "no" | "grade" | "section" | "school"
 * المجموعة: أقرب عنصر [data-stu-group] أو صف الجدول tr أو النموذج.
 * مصدر المدرسة: data-stu-school="<selector>" على المجموعة (قيمة رقم المدرسة أو اسمها)،
 *              وإلا خانة data-stu="school" داخل المجموعة.
 * الرابط: <script src="student_lookup.js" data-url="..."> أو window.STUDENT_LOOKUP_URL
 */
(function () {
    "use strict";
    var me = document.currentScript;
    var URL = (me && me.getAttribute("data-url")) || window.STUDENT_LOOKUP_URL;
    if (!URL) return;

    var css = document.createElement("style");
    css.textContent =
        ".stu-pop{position:absolute;z-index:9999;background:#fff;border:1px solid #cfe3ea;border-radius:10px;" +
        "box-shadow:0 10px 26px rgba(10,39,64,.16);max-height:300px;overflow-y:auto;direction:rtl;text-align:right;" +
        "font-family:inherit;min-width:280px;padding:4px 0}" +
        ".stu-pop .it{padding:7px 12px;cursor:pointer;line-height:1.45;border-bottom:1px solid #f1f5f9}" +
        ".stu-pop .it:last-child{border-bottom:0}" +
        ".stu-pop .it.on,.stu-pop .it:hover{background:#ecfeff}" +
        ".stu-pop .nm{font-weight:bold;color:#0a2740;font-size:13.5px}" +
        ".stu-pop .mt{font-size:11.5px;color:#64748b}" +
        ".stu-pop .mt b{color:#0e7490;font-weight:bold}" +
        ".stu-pop .empty{padding:8px 12px;font-size:12.5px;color:#64748b}" +
        ".stu-pop .it.nw .nm{color:#b91c1c}" +
        "input.stu-new{border-color:#dc2626!important;background:#fff5f5!important;color:#b91c1c!important;font-weight:bold}" +
        ".stu-flag{display:block;margin-top:3px;font-size:11.5px;line-height:1.4;color:#b91c1c;font-weight:bold;text-align:right}";
    document.head.appendChild(css);

    var pop = document.createElement("div");
    pop.className = "stu-pop";
    pop.style.display = "none";
    document.body.appendChild(pop);
    pop.addEventListener("mousedown", function (e) { e.preventDefault(); });

    var cur = null, items = [], idx = -1, timer = null, seq = 0;

    function group(el) {
        return el.closest("[data-stu-group]") || el.closest("tr") || el.form || document;
    }
    function field(g, kind) { return g.querySelector('[data-stu="' + kind + '"]'); }
    function schoolValue(g) {
        var holder = g.closest ? (g.closest("[data-stu-school]") || (g.hasAttribute && g.hasAttribute("data-stu-school") ? g : null)) : null;
        var sel = holder ? holder.getAttribute("data-stu-school") : (document.body.getAttribute("data-stu-school") || "");
        if (sel) { var s = document.querySelector(sel); if (s && s.value) return s.value; }
        var f = field(g, "school");
        return f ? f.value.trim() : "";
    }
    function esc(t) { return String(t || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

    function hide() { pop.style.display = "none"; cur = null; items = []; idx = -1; }
    function place(el) {
        var r = el.getBoundingClientRect();
        pop.style.top = (window.scrollY + r.bottom + 3) + "px";
        var w = Math.max(r.width, 300);
        pop.style.width = w + "px";
        pop.style.left = (window.scrollX + r.right - w) + "px";
        if (parseFloat(pop.style.left) < 4) pop.style.left = "4px";
    }
    function render() {
        if (!cur) return;
        if (!items.length) {
            pop.innerHTML = '<div class="empty">لا يوجد طالب مطابق في كشف الطلبة' + (schoolValue(group(cur)) ? " لهذه المدرسة" : "") + "</div>";
        } else {
            pop.innerHTML = items.map(function (s, i) {
                var meta = (s.new ? '<span style="color:#b91c1c">⚠ مضاف من استمارة (غير موجود في الكشف)</span> · ' : "") + "<b>" + esc(s.no || s.id) + "</b>" + (s.section ? " · الشعبة " + esc(s.section) : "") +
                    (s.track ? " · " + esc(s.track) : "") + (schoolValue(group(cur)) ? "" : " · " + esc(s.school));
                return '<div class="it' + (i === idx ? " on" : "") + (s.new ? " nw" : "") + '" data-i="' + i + '"><div class="nm">' + (s.new ? "⚠ " : "") + esc(s.name) + '</div><div class="mt">' + meta + "</div></div>";
            }).join("");
        }
        place(cur);
        pop.style.display = "block";
    }
    function setVal(el, v) {
        if (!el || v == null || v === "" || el.value === v) return;
        el.value = v;
        ["input", "change", "blur"].forEach(function (t) { el.dispatchEvent(new Event(t, { bubbles: t !== "blur" })); });
    }
    function pick(i) {
        var s = items[i];
        if (!s || !cur) return;
        var g = group(cur), active = cur;
        hide();
        setVal(field(g, "name"), s.name);
        setVal(field(g, "no"), s.no || s.id);
        setVal(field(g, "grade"), s.grade);
        setVal(field(g, "section"), s.section);
        var sch = field(g, "school");
        if (sch && !sch.value.trim()) setVal(sch, s.school);
        var nm = field(g, "name");
        if (nm) nm.setAttribute("data-stu-ok", s.new ? "" : nm.value);
        flag(g, !s.new ? false : true);
        active.focus();
    }

    // ---- تنبيه: طالب غير موجود في كشف الطلبة (حيث يوجد data-stu-flag) ----
    var AR = { "أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي", "ـ": "" };
    function norm(t) {
        return String(t || "").replace(/[أإآةىؤئـ]/g, function (c) { return AR[c]; }).replace(/[\u064B-\u0652]/g, "")
            .replace(/(^|\s)(بن|بنت)(?=\s|$)/g, " ").replace(/\s+/g, " ").trim();
    }
    function flagOn(g) { return !!(g.closest && g.closest("[data-stu-flag]")); }
    function flag(g, on) {
        if (!g || !g.querySelector || !flagOn(g)) return;
        var nm = field(g, "name");
        if (!nm) return;
        var box = nm.parentNode.querySelector(".stu-flag");
        nm.classList.toggle("stu-new", !!on);
        if (on && !box) {
            box = document.createElement("span");
            box.className = "stu-flag";
            box.textContent = "⚠ غير موجود في كشف الطلبة";
            box.title = "سيُضاف إلى قائمة طلبة المدرسة بالأحمر عند حفظ الاستمارة";
            nm.title = box.title;
            nm.parentNode.appendChild(box);
        } else if (!on && box) { box.remove(); nm.title = ""; }
    }
    function verify(g) {
        if (!flagOn(g)) return;
        var nm = field(g, "name"), no = field(g, "no");
        var name = nm ? nm.value.trim() : "", num = no ? no.value.trim() : "";
        if (!name) { flag(g, false); return; }
        if (nm.getAttribute("data-stu-ok") === nm.value) { flag(g, false); return; }
        var school = schoolValue(g);
        var reqs = [fetch(URL + "?q=" + encodeURIComponent(name) + "&school=" + encodeURIComponent(school), { credentials: "same-origin" })];
        if (/^\d{3,}$/.test(num)) reqs.push(fetch(URL + "?q=" + encodeURIComponent(num) + "&school=", { credentials: "same-origin" }));
        Promise.all(reqs).then(function (rs) { return Promise.all(rs.map(function (r) { return r.ok ? r.json() : { items: [] }; })); })
            .then(function (ds) {
                var key = norm(name), found = false;
                (ds[0].items || []).forEach(function (s) { if (!s.new && norm(s.name) === key) found = true; });
                if (ds[1]) (ds[1].items || []).forEach(function (s) { if (!s.new && (s.id === num)) found = true; });
                if (found) nm.setAttribute("data-stu-ok", nm.value);
                flag(g, !found);
            }).catch(function () {});
    }
    document.addEventListener("focusout", function (e) {
        var el = e.target;
        if (!e.isTrusted || !el.matches || !el.matches('[data-stu="name"],[data-stu="no"]')) return;
        var g = group(el);
        setTimeout(function () { verify(g); }, 250);
    });
    function verifyAll() {
        document.querySelectorAll('[data-stu-flag] [data-stu="name"]').forEach(function (nm) { if (nm.value.trim()) verify(group(nm)); });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", verifyAll); else verifyAll();
    document.addEventListener("change", function (e) {
        if (e.target && e.target.matches && e.target.matches("#school")) setTimeout(verifyAll, 50);
    });
    function search(el) {
        var q = el.value.trim(), kind = el.getAttribute("data-stu");
        var g = group(el), school = schoolValue(g);
        var enough = kind === "no" ? /^\d{3,}$/.test(q) : q.length >= 2;
        if (!enough) { hide(); return; }
        var my = ++seq;
        fetch(URL + "?q=" + encodeURIComponent(q) + "&school=" + encodeURIComponent(school), { credentials: "same-origin" })
            .then(function (r) { return r.ok ? r.json() : { items: [] }; })
            .then(function (d) {
                if (my !== seq || document.activeElement !== el) return;
                cur = el; items = d.items || []; idx = items.length ? 0 : -1; render();
            })
            .catch(function () {});
    }

    document.addEventListener("input", function (e) {
        var el = e.target;
        if (!e.isTrusted || !el.matches || !el.matches('[data-stu="name"],[data-stu="no"]')) return;
        clearTimeout(timer);
        timer = setTimeout(function () { search(el); }, 220);
    });
    document.addEventListener("keydown", function (e) {
        if (!cur || e.target !== cur || pop.style.display === "none") return;
        if (e.key === "ArrowDown") { idx = Math.min(items.length - 1, idx + 1); render(); e.preventDefault(); }
        else if (e.key === "ArrowUp") { idx = Math.max(0, idx - 1); render(); e.preventDefault(); }
        else if (e.key === "Enter" && idx >= 0) { pick(idx); e.preventDefault(); }
        else if (e.key === "Escape") { hide(); }
    });
    pop.addEventListener("click", function (e) {
        var it = e.target.closest(".it");
        if (it) pick(+it.getAttribute("data-i"));
    });
    document.addEventListener("focusout", function (e) { if (e.target === cur) setTimeout(function () { if (document.activeElement !== cur) hide(); }, 150); });
    window.addEventListener("resize", function () { if (cur) place(cur); });
    window.addEventListener("scroll", function () { if (cur) place(cur); }, true);
})();
