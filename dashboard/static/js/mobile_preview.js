/* معاينة الاستمارات والتقارير والكشوف على الهاتف
   - ملفات PDF لا تُعرض جيدًا داخل إطار على الهاتف (تظهر مقتطعة أو لا تظهر)،
     فتُفتح في صفحة كاملة، ويبقى في نافذة المعاينة زر لفتحها مرة أخرى.
   - صفحات الكشوف (HTML) تُصغَّر تلقائيًا لتظهر كاملة بعرض الشاشة. */
(function () {
    if (window.top !== window) return;
    var mobile = window.matchMedia("(max-width: 820px)").matches;
    if (!mobile) return;

    var PDF_RE = /\/pdf(\/|\?|$)|inline=1|\.pdf(\?|$)/i;
    var desc = Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype, "src");
    if (!desc || !desc.set) return;

    function isPreviewFrame(frame) {
        return !!frame.closest("#kpv, #pv, .pv, .kpv, .ah-preview, [id$='preview'], [class*='preview']");
    }

    function panelFor(frame) {
        var host = frame.parentNode;
        var panel = host.querySelector(".mpv-panel");
        if (!panel) {
            panel = document.createElement("div");
            panel.className = "mpv-panel";
            panel.innerHTML =
                '<div class="mpv-ic">📄</div>' +
                '<p>المعاينة على الهاتف تُفتح في صفحة كاملة لتظهر الاستمارة كاملة وواضحة.</p>' +
                '<a class="mpv-open" target="_blank" rel="noopener">فتح المعاينة بملء الشاشة</a>';
            host.appendChild(panel);
        }
        return panel;
    }

    function showPdf(frame, url) {
        var loading = frame.parentNode.querySelector("[class*='loading']");
        if (loading) loading.style.display = "none";
        var panel = panelFor(frame);
        panel.querySelector(".mpv-open").href = url;
        panel.style.display = "flex";
        frame.style.display = "none";
    }

    function fitHtml(frame) {
        try {
            var doc = frame.contentDocument;
            if (!doc || !doc.body || (doc.contentType && doc.contentType.indexOf("html") === -1)) return;
            var root = doc.documentElement;
            root.style.zoom = "";
            var wide = Math.max(root.scrollWidth, doc.body.scrollWidth);
            var avail = frame.clientWidth;
            if (wide > avail + 4 && avail > 0) {
                root.style.zoom = (avail / wide).toFixed(3);
            }
        } catch (e) { /* مصدر آخر */ }
    }

    Object.defineProperty(HTMLIFrameElement.prototype, "src", {
        configurable: true,
        enumerable: desc.enumerable,
        get: function () { return desc.get.call(this); },
        set: function (value) {
            var url = String(value || "");
            if (url && isPreviewFrame(this) && PDF_RE.test(url)) {
                showPdf(this, url);
                window.open(url, "_blank");
                return;
            }
            if (isPreviewFrame(this)) {
                var panel = this.parentNode && this.parentNode.querySelector(".mpv-panel");
                if (panel) panel.style.display = "none";
                this.style.display = "";
                var self = this;
                this.addEventListener("load", function once() {
                    self.removeEventListener("load", once);
                    fitHtml(self);
                });
            }
            desc.set.call(this, value);
        }
    });

    // إطارات المعاينة المكتوبة مباشرة في الصفحة (مثل معاينة الاستمارة بعد الحفظ)
    function initStatic() {
        document.querySelectorAll("iframe[src]").forEach(function (frame) {
            if (!isPreviewFrame(frame)) return;
            var url = frame.getAttribute("src");
            if (PDF_RE.test(url)) {
                frame.removeAttribute("src");
                showPdf(frame, url);
            } else {
                fitHtml(frame);
                frame.addEventListener("load", function () { fitHtml(frame); });
            }
        });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initStatic);
    else initStatic();

    var css = document.createElement("style");
    css.textContent =
        ".mpv-panel{position:absolute;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:24px;text-align:center;background:#f8fafc;font-family:Calibri,'Segoe UI',Arial,sans-serif;}" +
        ".mpv-panel .mpv-ic{font-size:54px;}" +
        ".mpv-panel p{margin:0;color:#475569;font-size:15px;line-height:1.7;max-width:320px;}" +
        ".mpv-panel .mpv-open{display:inline-flex;padding:12px 22px;border-radius:12px;background:#0f7f86;color:#fff !important;font-weight:bold;font-size:16px;text-decoration:none;box-shadow:0 8px 18px rgba(15,127,134,.3);}" +
        "#kpv .kpv-box,#pv .pv-box,.ah-preview .ah-preview-box{width:100% !important;height:100% !important;border-radius:0 !important;}" +
        "#kpv,#pv,.ah-preview{padding:0 !important;}";
    document.head.appendChild(css);
})();
