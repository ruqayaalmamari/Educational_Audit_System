/* قائمة اختيار المدرسة القابلة للبحث (نفس قائمة بوابة المدارس).
   تُحوّل كل <select data-school-combo> إلى حقل بحث بقائمة منسدلة: تظهر عشر مدارس مع تمرير،
   ويُبحث بالاسم أو الرمز. تبقى القائمة الأصلية مخفية في النموذج، فتُرسل قيمتها ويعمل كل ما يستمع لتغيّرها. */
(function () {
    var CSS = ".sc-wrap{position:relative;display:block;min-width:0}" +
        ".sc-in{font:inherit;font-size:14px;padding:8px 10px;border:1px solid #cbd5e1;border-radius:10px;background:#fff;color:inherit}" +
        ".sc-in:focus{outline:2px solid #99e3ec;border-color:#14b8cc}" +
        ".sc-wrap .sc-in{width:100%;box-sizing:border-box;padding-inline-end:30px !important;cursor:pointer}" +
        ".sc-arrow{position:absolute;inset-inline-end:10px;top:50%;transform:translateY(-50%);color:#0e7490;pointer-events:none;font-size:14px}" +
        ".sc-dd{position:absolute;z-index:60;top:calc(100% + 4px);right:0;left:0;min-width:260px;background:#fff;border:1px solid #a5d8e2;" +
        "border-radius:10px;box-shadow:0 10px 24px rgba(15,80,100,.15);max-height:410px;overflow-y:auto;text-align:start}" +
        ".sc-opt{display:flex;justify-content:space-between;gap:10px;align-items:center;padding:0 12px;height:41px;cursor:pointer;" +
        "border-bottom:1px solid #eef6f8;font-size:14px;color:#0a2740;font-weight:normal}" +
        ".sc-opt span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}" +
        ".sc-opt small{color:#64748b;white-space:nowrap;flex:none}" +
        ".sc-opt:hover,.sc-opt.act{background:#e6f6f9}.sc-opt.sel{font-weight:bold;color:#0e5e72;background:#f0fafb}" +
        ".sc-none{padding:10px 12px;color:#b91c1c;font-size:13px}.sc-in.sc-bad{border-color:#dc2626 !important;outline:2px solid #fecaca}" +
        "@media print{.sc-arrow,.sc-dd{display:none !important}}";

    function norm(t) { return (t || "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").toLowerCase(); }

    function enhance(sel) {
        if (sel.dataset.scDone) return;
        sel.dataset.scDone = "1";
        var en = document.documentElement.lang === "en" || sel.dataset.en === "1";
        var first = sel.querySelector('option[value=""]');
        var wrap = document.createElement("span"), inp = document.createElement("input"),
            arrow = document.createElement("span"), dd = document.createElement("div"), none = document.createElement("div");
        wrap.className = "sc-wrap";
        inp.className = (sel.className ? sel.className + " " : "") + "sc-in";
        inp.type = "text"; inp.autocomplete = "off";
        inp.setAttribute("role", "combobox"); inp.setAttribute("aria-expanded", "false");
        inp.placeholder = sel.dataset.placeholder || (en ? "Choose from the list or type part of the name or code…" : "اختر من القائمة أو اكتب جزءًا من الاسم أو الرمز…");
        if (sel.getAttribute("aria-label")) inp.setAttribute("aria-label", sel.getAttribute("aria-label"));
        arrow.className = "sc-arrow"; arrow.textContent = "▾"; arrow.setAttribute("aria-hidden", "true");
        dd.className = "sc-dd"; dd.setAttribute("role", "listbox"); dd.hidden = true;
        none.className = "sc-none"; none.hidden = true; none.textContent = en ? "No school with this name." : "لا توجد مدرسة بهذا الاسم.";

        var opts = [];
        Array.prototype.forEach.call(sel.options, function (o) {
            if (!o.value) return;
            var d = document.createElement("div"), s = document.createElement("span"), sm = document.createElement("small");
            d.className = "sc-opt"; d.setAttribute("role", "option"); d.dataset.value = o.value;
            s.textContent = (o.dataset.label || o.textContent).trim();
            sm.textContent = o.dataset.code || "";
            d.dataset.q = s.textContent + " " + sm.textContent;
            d.appendChild(s); d.appendChild(sm); dd.appendChild(d); opts.push(d);
        });
        dd.appendChild(none);

        // القائمة الأصلية تبقى في النموذج مخفية، والإلزام ينتقل إلى الحقل الظاهر
        var required = sel.required;
        sel.required = false;
        sel.style.display = "none";
        sel.parentNode.insertBefore(wrap, sel);
        wrap.appendChild(inp); wrap.appendChild(arrow); wrap.appendChild(dd); wrap.appendChild(sel);
        if (sel.id) { var lab = document.querySelector('label[for="' + sel.id + '"]'); if (lab) { inp.id = sel.id + "_search"; lab.setAttribute("for", inp.id); } }

        var act = -1;
        function current() { var o = sel.options[sel.selectedIndex]; return o && o.value ? (o.dataset.label || o.textContent).trim() : ""; }
        function sync() {
            inp.value = current(); inp.classList.remove("sc-bad");
            opts.forEach(function (o) { o.classList.toggle("sel", o.dataset.value === sel.value); });
        }
        function visible() { return opts.filter(function (o) { return !o.hidden; }); }
        function setAct(i) {
            var v = visible(); opts.forEach(function (o) { o.classList.remove("act"); });
            act = i; if (i >= 0 && v[i]) { v[i].classList.add("act"); v[i].scrollIntoView({ block: "nearest" }); }
        }
        function filter(q) {
            q = norm(q.trim()); var n = 0;
            opts.forEach(function (o) { var show = !q || norm(o.dataset.q).indexOf(q) >= 0; o.hidden = !show; if (show) n++; });
            none.hidden = n > 0; setAct(-1);
        }
        function open() {
            dd.hidden = false; inp.setAttribute("aria-expanded", "true");
            var s = dd.querySelector(".sc-opt.sel"); if (s && !s.hidden) s.scrollIntoView({ block: "center" });
        }
        function close() { dd.hidden = true; inp.setAttribute("aria-expanded", "false"); }
        function pick(o) {
            close();
            if (sel.value !== o.dataset.value) {
                sel.value = o.dataset.value;
                sync();
                sel.dispatchEvent(new Event("change", { bubbles: true }));
            } else { sync(); }
        }
        inp.addEventListener("focus", function () { filter(""); open(); inp.select(); });
        inp.addEventListener("click", function () { if (dd.hidden) { filter(""); open(); } });
        inp.addEventListener("input", function () { filter(inp.value); open(); });
        inp.addEventListener("keydown", function (e) {
            var v = visible();
            if (e.key === "ArrowDown") { e.preventDefault(); if (dd.hidden) open(); setAct(Math.min(act + 1, v.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setAct(Math.max(act - 1, 0)); }
            else if (e.key === "Enter") {
                if (!dd.hidden) { e.preventDefault(); var o = v[act >= 0 ? act : 0]; if (v.length === 1 || act >= 0) { if (o) pick(o); } }
            } else if (e.key === "Escape") { close(); sync(); }
        });
        dd.addEventListener("mousedown", function (e) { e.preventDefault(); });
        dd.addEventListener("click", function (e) { var o = e.target.closest(".sc-opt"); if (o) pick(o); });
        inp.addEventListener("blur", function () { setTimeout(function () { close(); sync(); }, 120); });
        sel.addEventListener("change", sync);
        if (sel.form && required) {
            sel.form.addEventListener("submit", function (e) {
                if (!sel.value) { e.preventDefault(); e.stopImmediatePropagation(); inp.classList.add("sc-bad"); inp.focus(); }
            }, true);
        }
        sync();
        sel._scSync = sync;  // لمن يغيّر القيمة برمجيًا: sel._scSync()
    }

    function init() {
        if (!document.getElementById("sc-style")) {
            var st = document.createElement("style"); st.id = "sc-style"; st.textContent = CSS; document.head.appendChild(st);
        }
        document.querySelectorAll("select[data-school-combo]").forEach(enhance);
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
    window.SchoolCombo = { init: init };
})();
