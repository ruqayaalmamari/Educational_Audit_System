/*
 * تصوير ختم المدرسة من ورقة بيضاء:
 * - حذف البياض وإبقاء حبر الختم بلونه على خلفية شفافة
 * - قص الصورة على حدود الختم
 * - كاميرا حيّة مع معاينة فورية والتقاط تلقائي عند ثبات الصورة
 * كل المعالجة داخل المتصفح، ولا يُرفع إلا صورة الختم الصغيرة (PNG).
 */
(function () {
    "use strict";

    var OUT_MAX = 700;

    // تقدير لون الورق: متوسط ألمع 20% من البكسلات
    function paperColor(d, n) {
        var hist = new Uint32Array(256), i, l;
        for (i = 0; i < n; i++) {
            l = (d[i * 4] * 3 + d[i * 4 + 1] * 6 + d[i * 4 + 2]) / 10 | 0;
            hist[l]++;
        }
        var target = n * 0.2, acc = 0, cut = 255;
        for (l = 255; l >= 0; l--) { acc += hist[l]; if (acc >= target) { cut = l; break; } }
        var r = 0, g = 0, b = 0, c = 0;
        for (i = 0; i < n; i++) {
            l = (d[i * 4] * 3 + d[i * 4 + 1] * 6 + d[i * 4 + 2]) / 10 | 0;
            if (l >= cut) { r += d[i * 4]; g += d[i * 4 + 1]; b += d[i * 4 + 2]; c++; }
        }
        c = c || 1;
        return [r / c, g / c, b / c];
    }

    /* معالجة صورة (canvas) → {canvas: الختم المقصوص الشفاف, coverage, box} */
    function process(src, opts) {
        opts = opts || {};
        var w = src.width, h = src.height;
        var ctx = src.getContext("2d", { willReadFrequently: true });
        var img = ctx.getImageData(0, 0, w, h), d = img.data, n = w * h;
        var paper = paperColor(d, n);
        var pl = (paper[0] * 3 + paper[1] * 6 + paper[2]) / 10;
        var lo = 26 * pl / 255 + 6, hi = 105 * pl / 255 + 10;
        var out = new Uint8ClampedArray(n * 4);
        var minX = w, minY = h, maxX = -1, maxY = -1, ink = 0;
        for (var y = 0; y < h; y++) {
            for (var x = 0; x < w; x++) {
                var i = (y * w + x) * 4;
                var dr = paper[0] - d[i], dg = paper[1] - d[i + 1], db = paper[2] - d[i + 2];
                var dist = Math.max(dr, dg, db);
                var a = (dist - lo) / (hi - lo);
                if (a <= 0) continue;
                if (a > 1) a = 1;
                // فصل لون الحبر عن الورق: الملاحظ = a×حبر + (1−a)×ورق
                var r = Math.max(0, Math.min(255, (d[i] - (1 - a) * paper[0]) / a));
                var g = Math.max(0, Math.min(255, (d[i + 1] - (1 - a) * paper[1]) / a));
                var bl = Math.max(0, Math.min(255, (d[i + 2] - (1 - a) * paper[2]) / a));
                // إبراز لون الحبر: تشبيع أقوى وتغميق خفيف حتى لا يبدو رماديًا
                var m = (r + g + bl) / 3, sat = opts.saturate || 2.1, dark = 0.82;
                r = (m + (r - m) * sat) * dark; g = (m + (g - m) * sat) * dark; bl = (m + (bl - m) * sat) * dark;
                out[i] = r < 0 ? 0 : r > 255 ? 255 : r;
                out[i + 1] = g < 0 ? 0 : g > 255 ? 255 : g;
                out[i + 2] = bl < 0 ? 0 : bl > 255 ? 255 : bl;
                // حبر أكثف (أقل شفافية) في الخطوط الخفيفة
                out[i + 3] = Math.min(1, Math.pow(a, 0.7) * 1.15) * 255;
                if (a > 0.45) {
                    ink++;
                    if (x < minX) minX = x; if (x > maxX) maxX = x;
                    if (y < minY) minY = y; if (y > maxY) maxY = y;
                }
            }
        }
        var coverage = ink / n;
        var res = { coverage: coverage, canvas: null, box: null };
        if (maxX < 0 || ink < 30) return res;
        // هامش صغير حول الختم
        var mx = Math.round((maxX - minX) * 0.05) + 2, my = Math.round((maxY - minY) * 0.05) + 2;
        minX = Math.max(0, minX - mx); minY = Math.max(0, minY - my);
        maxX = Math.min(w - 1, maxX + mx); maxY = Math.min(h - 1, maxY + my);
        var cw = maxX - minX + 1, ch = maxY - minY + 1;
        res.box = [minX, minY, cw, ch];
        var full = document.createElement("canvas");
        full.width = w; full.height = h;
        full.getContext("2d").putImageData(new ImageData(out, w, h), 0, 0);
        var scale = Math.min(1, (opts.max || OUT_MAX) / Math.max(cw, ch));
        var c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(cw * scale)); c.height = Math.max(1, Math.round(ch * scale));
        var cx = c.getContext("2d");
        cx.imageSmoothingQuality = "high";
        cx.drawImage(full, minX, minY, cw, ch, 0, 0, c.width, c.height);
        res.canvas = c;
        return res;
    }

    function imageToCanvas(img, maxSide) {
        var w = img.naturalWidth || img.videoWidth || img.width, h = img.naturalHeight || img.videoHeight || img.height;
        var s = Math.min(1, (maxSide || 1600) / Math.max(w, h));
        var c = document.createElement("canvas");
        c.width = Math.round(w * s); c.height = Math.round(h * s);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        return c;
    }

    /* قراءة ملف صورة (من الهاتف أو ملف ممسوح) ثم معالجته */
    function fromFile(file, done) {
        var url = URL.createObjectURL(file), img = new Image();
        img.onload = function () {
            var c = imageToCanvas(img, 1800);
            URL.revokeObjectURL(url);
            done(process(c));
        };
        img.onerror = function () { URL.revokeObjectURL(url); done({ coverage: 0, canvas: null, error: true }); };
        img.src = url;
    }

    /*
     * كاميرا حيّة داخل عنصر: فيديو + إطار إرشادي + معاينة الختم بعد التنظيف
     * opts: {onCapture(res), auto: true}
     */
    function live(container, opts) {
        opts = opts || {};
        container.innerHTML =
            '<div class="sk-cam"><video playsinline muted autoplay></video><div class="sk-guide"><span></span></div></div>' +
            '<div class="sk-row"><div class="sk-prev"><canvas></canvas><em>معاينة الختم</em></div>' +
            '<div class="sk-side"><p class="sk-status">جارٍ فتح الكاميرا…</p>' +
            '<div class="sk-meter"><i></i></div>' +
            '<button type="button" class="sk-snap">📸 التقاط الآن</button></div></div>';
        var video = container.querySelector("video"), prev = container.querySelector(".sk-prev canvas"),
            status = container.querySelector(".sk-status"), meter = container.querySelector(".sk-meter i"),
            snap = container.querySelector(".sk-snap");
        var stream = null, timer = null, stopped = false, lastSig = null, stableSince = 0, work = document.createElement("canvas");

        function crop(maxSide) {
            // منطقة الإطار الإرشادي: مربع في وسط الصورة بعرض 70%
            var vw = video.videoWidth, vh = video.videoHeight;
            var side = Math.min(vw, vh) * 0.7, sx = (vw - side) / 2, sy = (vh - side) / 2;
            var s = Math.min(1, maxSide / side);
            work.width = Math.round(side * s); work.height = Math.round(side * s);
            work.getContext("2d", { willReadFrequently: true }).drawImage(video, sx, sy, side, side, 0, 0, work.width, work.height);
            return work;
        }
        function signature(c) {
            var t = document.createElement("canvas"); t.width = 24; t.height = 24;
            var x = t.getContext("2d", { willReadFrequently: true }); x.drawImage(c, 0, 0, 24, 24);
            var d = x.getImageData(0, 0, 24, 24).data, s = new Float32Array(576);
            for (var i = 0; i < 576; i++) s[i] = (d[i * 4] + d[i * 4 + 1] + d[i * 4 + 2]) / 3;
            return s;
        }
        function show(res) {
            var ctx = prev.getContext("2d");
            prev.width = 220; prev.height = 220;
            ctx.clearRect(0, 0, 220, 220);
            if (!res.canvas) return;
            var s = Math.min(200 / res.canvas.width, 200 / res.canvas.height);
            var w = res.canvas.width * s, h = res.canvas.height * s;
            ctx.drawImage(res.canvas, (220 - w) / 2, (220 - h) / 2, w, h);
        }
        function capture() {
            if (stopped) return;
            var res = process(crop(1400));
            if (!res.canvas) { status.textContent = "لم يظهر ختم واضح داخل الإطار. قرّب الهاتف من الختم."; return; }
            stop();
            show(res);
            if (opts.onCapture) opts.onCapture(res);
        }
        function tick() {
            if (stopped || !video.videoWidth) return;
            var c = crop(260), res = process(c, { max: 220 });
            show(res);
            var cov = res.coverage, ok = cov > 0.015 && cov < 0.55 && res.box;
            // الختم لا يلامس حواف الإطار
            if (ok) {
                var b = res.box, m = 3;
                if (b[0] <= m || b[1] <= m || b[0] + b[2] >= c.width - m || b[1] + b[3] >= c.height - m) ok = false;
            }
            var sig = signature(c), diff = 99;
            if (lastSig) { diff = 0; for (var i = 0; i < sig.length; i++) diff += Math.abs(sig[i] - lastSig[i]); diff /= sig.length; }
            lastSig = sig;
            var now = Date.now();
            if (ok && diff < 5) { if (!stableSince) stableSince = now; } else stableSince = 0;
            var p = stableSince ? Math.min(1, (now - stableSince) / 1200) : 0;
            meter.style.width = Math.round(p * 100) + "%";
            if (!ok) status.textContent = cov <= 0.015 ? "وجّه الكاميرا إلى الختم داخل الإطار" : "أبعد الهاتف قليلًا ليظهر الختم كاملًا داخل الإطار";
            else status.textContent = p < 1 ? "ثبّت الهاتف…" : "تم";
            if (opts.auto !== false && p >= 1) capture();
        }
        function stop() {
            stopped = true;
            if (timer) clearInterval(timer);
            if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
        }
        snap.addEventListener("click", capture);
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.isSecureContext) {
            status.textContent = "الكاميرا الحيّة تحتاج رابطًا آمنًا (https). استخدم «صورة من الهاتف» بدلًا منها.";
            snap.disabled = true;
            return { stop: stop, unsupported: true };
        }
        navigator.mediaDevices.getUserMedia({
            video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
            audio: false
        }).then(function (s) {
            if (stopped) { s.getTracks().forEach(function (t) { t.stop(); }); return; }
            stream = s; video.srcObject = s;
            status.textContent = "وجّه الكاميرا إلى الختم داخل الإطار";
            timer = setInterval(tick, 160);
        }).catch(function () {
            status.textContent = "تعذر فتح الكاميرا. اسمح للمتصفح باستخدامها، أو استخدم «صورة من الهاتف».";
            snap.disabled = true;
        });
        return { stop: stop };
    }

    function checker(canvas) {
        // عرض الختم فوق خلفية مربعات (توضح الشفافية)
        var c = document.createElement("canvas");
        c.width = canvas.width; c.height = canvas.height;
        var x = c.getContext("2d");
        for (var i = 0; i < c.width; i += 12) for (var j = 0; j < c.height; j += 12) {
            x.fillStyle = ((i + j) / 12) % 2 ? "#eef2f6" : "#fff"; x.fillRect(i, j, 12, 12);
        }
        x.drawImage(canvas, 0, 0);
        return c;
    }

    window.StampKit = { process: process, fromFile: fromFile, live: live, checker: checker };
})();
