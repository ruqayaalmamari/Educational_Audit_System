/*
 * أدوات مساعدة للفاحص في استمارة الفحص والتدقيق:
 * 1) الحفظ التلقائي المؤقت على الجهاز واستعادة البيانات غير المحفوظة.
 * 2) استدعاء بيانات المعلم من استمارات سابقة برقم الملف، والتنبيه للتكرار.
 * 3) التحقق من حالات تعديل الدرجات وتاريخ الزيارة قبل الحفظ.
 */
(function () {
    "use strict";

    var CFG = window.AUDIT_HELPER || {};
    var EN = !!CFG.en;

    function t(ar, en) { return EN ? en : ar; }

    function ready(fn) {
        if (document.readyState !== "loading") fn();
        else document.addEventListener("DOMContentLoaded", fn);
    }

    function el(tag, cls, html) {
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (html != null) node.innerHTML = html;
        return node;
    }

    function esc(text) {
        return String(text == null ? "" : text)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;")
            .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function hhmm(date) {
        var h = String(date.getHours()).padStart(2, "0");
        var m = String(date.getMinutes()).padStart(2, "0");
        return h + ":" + m;
    }

    ready(function () {
        // استمارة الفحص نفسها (وليس نموذج «تسجيل الخروج» في الشريط العلوي)
        var tnField = document.querySelector("form [name='teacher_name']");
        var form = tnField ? tnField.form : null;
        if (!form || !form.querySelector("[name='teacher_name']")) return;

        /* ============================================================
         * 1) الحفظ التلقائي المؤقت
         * ============================================================ */
        var SKIP = {
            csrfmiddlewaretoken: 1, action: 1, draft_id: 1,
            subject: 1, subject_selector: 1, selected_adjustment_row: 1
        };
        var KEY = "audit-autosave:" + (CFG.userId || "u") + ":" + (CFG.team || "") +
            ":" + (CFG.subject || "") + ":" + (CFG.draftId || "new");
        var FLAG = "audit-autosave-submitted";
        var MAX_AGE = 7 * 24 * 3600 * 1000;

        var storage = null;
        try {
            storage = window.localStorage;
            storage.setItem("__t", "1");
            storage.removeItem("__t");
        } catch (e) { storage = null; }

        function collect() {
            var data = {};
            Array.prototype.forEach.call(form.elements, function (field) {
                if (!field.name || SKIP[field.name]) return;
                if (field.type === "submit" || field.type === "button" || field.type === "file") return;
                var value;
                if (field.type === "checkbox" || field.type === "radio") {
                    value = field.checked ? "1" : "";
                } else {
                    value = field.value;
                }
                (data[field.name] = data[field.name] || []).push(value);
            });
            return data;
        }

        function hasContent(data) {
            return ["teacher_name", "teacher_file_number", "student_name", "seat_number"]
                .some(function (name) {
                    return (data[name] || []).some(function (v) { return v && v.trim(); });
                });
        }

        function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

        var status = el("div", "ah-autosave-status");
        status.setAttribute("aria-live", "polite");
        document.body.appendChild(status);

        var lastSaved = null;
        var timer = null;

        function saveNow() {
            if (!storage) return;
            var data = collect();
            if (!hasContent(data)) return;
            var json = JSON.stringify(data);
            if (json === lastSaved) return;
            try {
                storage.setItem(KEY, JSON.stringify({ t: Date.now(), d: data }));
                lastSaved = json;
                status.textContent = t("✓ حُفظت نسخة مؤقتة على هذا الجهاز ", "✓ Draft kept on this device ") + hhmm(new Date());
                status.classList.add("show");
            } catch (e) { /* المساحة ممتلئة */ }
        }

        function scheduleSave() {
            clearTimeout(timer);
            timer = setTimeout(saveNow, 1500);
        }

        function restore(data) {
            var rows = (data.student_name || []).length;
            var tbody = document.getElementById("adjustment-rows");
            if (tbody && typeof window.addAdjustmentRow === "function") {
                var guard = 0;
                while (tbody.querySelectorAll(".adjustment-row").length < rows && guard++ < 10) {
                    window.addAdjustmentRow();
                }
            }
            Object.keys(data).forEach(function (name) {
                // form.elements تشمل الحقول المرتبطة بالاستمارة حتى خارج وسمها في الصفحة
                var fields = Array.prototype.filter.call(form.elements, function (f) { return f.name === name; });
                data[name].forEach(function (value, i) {
                    var field = fields[i];
                    if (!field) return;
                    if (field.type === "checkbox" || field.type === "radio") {
                        field.checked = value === "1";
                    } else {
                        field.value = value;
                    }
                    field.dispatchEvent(new Event("change", { bubbles: true }));
                });
            });
        }

        /* نقل البيانات المعبأة عند تغيير المادة (تُعاد الصفحة بقالب المادة الجديدة) */
        var CARRY = "audit-subject-carry";
        window.AUDIT_CARRY = function () {
            try { sessionStorage.setItem(CARRY, JSON.stringify({ t: Date.now(), d: collect(), k: KEY })); } catch (e) { }
        };
        var carried = null;
        try { carried = JSON.parse(sessionStorage.getItem(CARRY)); sessionStorage.removeItem(CARRY); } catch (e) { carried = null; }
        if (carried && carried.d && Date.now() - carried.t < 10 * 60 * 1000) {
            restore(carried.d);
            if (storage && carried.k && carried.k !== KEY) { try { storage.removeItem(carried.k); } catch (e) { } }
            status.textContent = t("✓ نُقلت البيانات المعبأة إلى المادة المختارة، لا تنس الحفظ", "✓ Your entries were kept for the new subject – remember to save");
            status.classList.add("show");
        } else {
            carried = null;
        }

        if (storage) {
            // بعد الحفظ الناجح على الخادم تُحذف النسخة المؤقتة
            var submittedKey = null;
            try { submittedKey = sessionStorage.getItem(FLAG); } catch (e) { }
            if (submittedKey) {
                try { sessionStorage.removeItem(FLAG); } catch (e) { }
                if (CFG.saved) storage.removeItem(submittedKey);
            }

            // تنظيف النسخ القديمة
            Object.keys(storage).forEach(function (k) {
                if (k.indexOf("audit-autosave:") !== 0) return;
                try {
                    var item = JSON.parse(storage.getItem(k));
                    if (!item || Date.now() - item.t > MAX_AGE) storage.removeItem(k);
                } catch (e) { storage.removeItem(k); }
            });

            var stored = null;
            try { stored = JSON.parse(storage.getItem(KEY)); } catch (e) { }

            if (!carried && stored && stored.d && !CFG.saved && !same(stored.d, collect()) && hasContent(stored.d)) {
                var when = new Date(stored.t);
                var bar = el("div", "ah-restore-bar",
                    "<span>💾 " + t("توجد بيانات لم تُحفظ في هذه الاستمارة من ", "Unsaved data was found for this form from ") +
                    "<strong>" + when.toLocaleDateString("en-GB") + " " + hhmm(when) + "</strong>" +
                    (stored.d.teacher_name && stored.d.teacher_name[0]
                        ? " – " + t("المعلم: ", "Teacher: ") + esc(stored.d.teacher_name[0]) : "") +
                    "</span>");
                var yes = el("button", "ah-btn ah-btn-primary", t("استعادة البيانات", "Restore"));
                var no = el("button", "ah-btn", t("تجاهل", "Discard"));
                yes.type = no.type = "button";
                yes.onclick = function () {
                    restore(stored.d);
                    bar.remove();
                    lastSaved = JSON.stringify(collect());
                    status.textContent = t("✓ تمت استعادة البيانات، لا تنس الحفظ", "✓ Data restored – remember to save");
                    status.classList.add("show");
                };
                no.onclick = function () {
                    storage.removeItem(KEY);
                    bar.remove();
                };
                bar.appendChild(yes);
                bar.appendChild(no);
                form.parentNode.insertBefore(bar, form);
            } else if (CFG.saved) {
                storage.removeItem(KEY);
            }

            lastSaved = JSON.stringify(collect());
            form.addEventListener("input", scheduleSave);
            form.addEventListener("change", scheduleSave);
            setInterval(saveNow, 20000);
            window.addEventListener("beforeunload", saveNow);
        }

        /* ============================================================
         * 2) بيانات المعلم من الاستمارات السابقة
         * ============================================================ */
        var fileInput = document.getElementById("teacher_file_number");
        var nameInput = document.getElementById("teacher_name");
        var yearInput = document.getElementById("appointment_year");
        var specInput = document.getElementById("teacher_specialization");
        var schoolSelect = document.getElementById("school");
        var duplicate = null;

        var box = el("div", "ah-teacher-box");
        box.hidden = true;
        var teacherRow = fileInput ? fileInput.closest(".audit-row") : null;
        if (teacherRow) teacherRow.parentNode.insertBefore(box, teacherRow.nextSibling);

        var lastQuery = "";
        var ignored = {};

        function lookup() {
            if (!fileInput || !CFG.lookupUrl) return;
            var value = fileInput.value.trim();
            if (value === lastQuery) return;
            lastQuery = value;
            duplicate = null;
            if (value.length < 3) { box.hidden = true; return; }

            var url = CFG.lookupUrl + "?file=" + encodeURIComponent(value) +
                "&subject=" + encodeURIComponent(CFG.subject || "") +
                "&exclude=" + encodeURIComponent(CFG.draftId || "");

            fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
                .then(function (r) { return r.ok ? r.json() : null; })
                .then(function (data) {
                    if (!data || !data.teacher) { box.hidden = true; return; }
                    render(data);
                })
                .catch(function () { box.hidden = true; });
        }

        function render(data) {
            var teacher = data.teacher;
            var filled = [];
            [[nameInput, teacher.name], [yearInput, teacher.appointment_year], [specInput, teacher.specialization]]
                .forEach(function (pair) {
                    var input = pair[0], value = pair[1];
                    if (input && value && !input.value.trim()) {
                        input.value = value;
                        input.classList.remove("required-error");
                        input.classList.add("ah-filled");
                        setTimeout(function () { input.classList.remove("ah-filled"); }, 2500);
                        input.dispatchEvent(new Event("change", { bubbles: true }));
                        filled.push(1);
                    }
                });

            var schoolId = schoolSelect ? schoolSelect.value : "";
            var visible = data.previous.filter(function (p) { return !ignored[p.id]; });
            // المطابقة برقم ملف المعلم والفاحص فقط (بغض النظر عن المدرسة والمادة)
            var mineDup = visible.filter(function (p) { return p.mine; });
            var othersSame = visible.filter(function (p) { return !p.mine; });
            duplicate = mineDup[0] || othersSame[0] || null;

            var html = "";
            if (filled.length) {
                html += "<div class='ah-ok'>✓ " + t(
                    "تمت تعبئة بيانات المعلم تلقائيًا من استمارة سابقة، راجعها قبل الحفظ.",
                    "Teacher details were filled from a previous form – please review.") + "</div>";
            } else if (
                (nameInput && teacher.name && nameInput.value.trim() !== teacher.name) ||
                (specInput && teacher.specialization && specInput.value.trim() !== teacher.specialization) ||
                (yearInput && teacher.appointment_year && yearInput.value.trim() !== teacher.appointment_year)
            ) {
                html += "<div class='ah-info'>" + t("بيانات المعلم المسجلة سابقًا: ", "Previously recorded: ") +
                    "<strong>" + esc(teacher.name) + "</strong>" +
                    (teacher.specialization ? " · " + esc(teacher.specialization) : "") +
                    (teacher.appointment_year ? " · " + esc(teacher.appointment_year) : "") +
                    " <button type='button' class='ah-btn ah-btn-small' data-fill>" + t("استخدامها", "Use these") + "</button></div>";
            }
            // قائمة منسدلة واحدة: استماراتك (تعديل/حذف/تجاهل) واستمارات غيرك بالأحمر مع اسم الفاحص
            html += "<details class='ah-prev'" + (visible.length ? " open" : "") + "><summary>" +
                (visible.length ? "⚠️ " : "") + t("الاستمارات السابقة لهذا المعلم", "Previous forms for this teacher") +
                " (" + visible.length + ")</summary><ul class='ah-dups'>";
            visible.forEach(function (p) {
                var text = esc(p.subject_name) + " – " + esc(p.school) + (p.date ? " – " + esc(p.date) : "") + (p.approved ? " <em class='ah-approved'>✔ " + t("معتمدة", "Approved") + "</em>" : "");
                if (p.mine) {
                    html += "<li class='mine' data-id='" + p.id + "'><span>" + text + "</span>" +
                        "<a class='ah-act ah-edit' href='" + esc(p.edit_url) + "' data-edit>" + t("تعديل", "Edit") + "</a>" +
                        (p.approved ? "" : "<button type='button' class='ah-act ah-del' data-del='" + esc(p.delete_url) + "'>" + t("حذف", "Delete") + "</button>") +
                        "<button type='button' class='ah-act ah-ign' data-ign='" + p.id + "'>" + t("تجاهل", "Ignore") + "</button></li>";
                } else {
                    html += "<li class='other' data-id='" + p.id + "'><span>" + text + "</span>" +
                        "<b class='ah-who'>👤 " + esc(p.examiner || "—") + "</b></li>";
                }
            });
            html += "</ul></details>";

            box.innerHTML = html;
            box.hidden = false;

            box.querySelectorAll("[data-ign]").forEach(function (b) {
                b.onclick = function () { ignored[b.getAttribute("data-ign")] = true; render(data); };
            });
            box.querySelectorAll("[data-edit]").forEach(function (a) {
                a.onclick = function (ev) {
                    if (!confirm(t("ستُفتح الاستمارة السابقة للتعديل، ولن تُحفظ الاستمارة الحالية. متابعة؟",
                                   "The previous form will open for editing; the current form will not be saved. Continue?"))) ev.preventDefault();
                };
            });
            box.querySelectorAll("[data-del]").forEach(function (b) {
                b.onclick = function () {
                    if (!confirm(t("حذف الاستمارة السابقة لهذا المعلم؟ ستنتقل إلى سلة المحذوفات.", "Delete the previous form? It will move to the trash."))) return;
                    var csrf = (document.querySelector("input[name=csrfmiddlewaretoken]") || {}).value || "";
                    b.disabled = true;
                    fetch(b.getAttribute("data-del"), {
                        method: "POST", credentials: "same-origin",
                        headers: { "X-CSRFToken": csrf, "X-Requested-With": "fetch" }
                    }).then(function (r) {
                        if (!r.ok) throw new Error("x");
                        var id = b.closest("li").getAttribute("data-id");
                        data.previous = data.previous.filter(function (p) { return String(p.id) !== String(id); });
                        if (!data.previous.length) { box.hidden = true; duplicate = null; return; }
                        render(data);
                    }).catch(function () {
                        b.disabled = false;
                        alert(t("تعذّر حذف الاستمارة.", "Could not delete the form."));
                    });
                };
            });

            var fillBtn = box.querySelector("[data-fill]");
            if (fillBtn) {
                fillBtn.onclick = function () {
                    if (nameInput && teacher.name) nameInput.value = teacher.name;
                    if (specInput && teacher.specialization) specInput.value = teacher.specialization;
                    if (yearInput && teacher.appointment_year) yearInput.value = teacher.appointment_year;
                    fillBtn.closest(".ah-info").remove();
                    scheduleSave();
                };
            }
        }

        if (fileInput) {
            fileInput.addEventListener("change", lookup);
            fileInput.addEventListener("blur", lookup);
            fileInput.addEventListener("input", function () {
                clearTimeout(fileInput._ahTimer);
                fileInput._ahTimer = setTimeout(lookup, 800);
            });
            if (schoolSelect) schoolSelect.addEventListener("change", function () {
                lastQuery = ""; lookup();
            });
            if (fileInput.value.trim()) lookup();
        }

        /* ============================================================
         * 4) الملاحظات الفنية المضافة: غير قابلة للتعديل، ولكل ملاحظة زر حذف
         * ============================================================ */
        document.querySelectorAll("[data-notes-target]").forEach(function (button) {
            var target = document.getElementById(button.getAttribute("data-notes-target"));
            if (!target || target._ahNotes) return;
            target._ahNotes = true;

            target.readOnly = true;
            target.style.display = "none";

            var list = el("ul", "ah-notes");
            target.parentNode.insertBefore(list, target.nextSibling);

            function lines() {
                return target.value.split("\n").map(function (n) { return n.trim(); }).filter(Boolean);
            }

            function render() {
                var notes = lines();
                list.innerHTML = "";
                if (!notes.length) {
                    list.appendChild(el("li", "ah-notes-empty", t("لا توجد ملاحظات مضافة.", "No notes added.")));
                    return;
                }
                notes.forEach(function (note, index) {
                    var item = el("li", "ah-note");
                    var text = el("span", "ah-note-text");
                    text.textContent = note;
                    var remove = el("button", "ah-note-remove", "&times;");
                    remove.type = "button";
                    remove.title = t("حذف الملاحظة", "Remove note");
                    remove.setAttribute("aria-label", t("حذف الملاحظة: ", "Remove note: ") + note);
                    remove.addEventListener("click", function () {
                        var current = lines();
                        current.splice(index, 1);
                        target.value = current.join("\n");
                        render();
                        target.dispatchEvent(new Event("change", { bubbles: true }));
                    });
                    item.appendChild(text);
                    item.appendChild(remove);
                    list.appendChild(item);
                });
            }

            // بعد زر «إضافة الملاحظات» (يعمل أولًا ثم نعيد العرض)
            button.addEventListener("click", function () {
                setTimeout(function () {
                    render();
                    target.dispatchEvent(new Event("change", { bubbles: true }));
                }, 0);
            });
            // عند استعادة البيانات المؤقتة
            target.addEventListener("change", function (event) {
                if (event.isTrusted === false && event._ahSkip) return;
                render();
            });

            render();
        });

        /* ============================================================
         * 3) التحقق قبل الحفظ
         * ============================================================ */
        var errorBox = el("div", "ah-errors");
        errorBox.hidden = true;
        var actions = form.querySelector(".form-final-actions");
        if (actions) actions.parentNode.insertBefore(errorBox, actions);
        else form.appendChild(errorBox);

        function mark(field, bad) {
            if (!field) return;
            field.classList.toggle("ah-invalid", bad);
        }

        function num(value) {
            if (value == null || String(value).trim() === "") return null;
            var n = Number(String(value).replace(",", "."));
            return isNaN(n) ? NaN : n;
        }

        function validate() {
            var errors = [];
            var warnings = [];
            form.querySelectorAll(".ah-invalid").forEach(function (f) { f.classList.remove("ah-invalid"); });

            // تاريخ الزيارة
            var visit = document.getElementById("visit_date");
            if (visit && visit.value) {
                var today = new Date(); today.setHours(23, 59, 59, 999);
                if (new Date(visit.value) > today) {
                    errors.push(t("تاريخ الزيارة لا يمكن أن يكون في المستقبل.", "Visit date cannot be in the future."));
                    mark(visit, true);
                }
            }

            // رقم الملف
            if (fileInput && fileInput.value.trim() && !/^[0-9٠-٩]+$/.test(fileInput.value.trim())) {
                warnings.push(t("رقم ملف المعلم يحتوي على أحرف غير رقمية.", "Teacher file number contains non-digits."));
            }

            // حالات تعديل الدرجات
            var rows = document.querySelectorAll("#adjustment-rows .adjustment-row");
            var seats = {};
            Array.prototype.forEach.call(rows, function (row, i) {
                var n = i + 1;
                var seat = row.querySelector("[name='seat_number']");
                var name = row.querySelector("[name='student_name']");
                var before = row.querySelector("[name='grade_before']");
                var after = row.querySelector("[name='grade_after']");
                var reason = row.querySelector("[name='adjustment_reason']");
                var custom = row.querySelector("[name='custom_adjustment_reason']");
                var tool = row.querySelector("[name='assessment_tool']");

                var parts = [seat, name, before, after].map(function (f) { return f && f.value.trim(); });
                var any = parts.some(Boolean) || (reason && reason.value) || (tool && tool.value);
                if (!any) return; // صف فارغ يُتجاهل

                var label = t("حالة التعديل رقم ", "Amendment #") + n + ": ";

                if (!seat || !seat.value.trim()) { warnings.push(label + t("رقم الجلوس فارغ.", "seat number is empty.")); mark(seat, true); }
                if (!name || !name.value.trim()) { warnings.push(label + t("اسم الطالب فارغ.", "student name is empty.")); mark(name, true); }

                var b = num(before && before.value), a = num(after && after.value);
                if (b === null) { warnings.push(label + t("الدرجة قبل التعديل فارغة.", "grade before is empty.")); mark(before, true); }
                if (a === null) { warnings.push(label + t("الدرجة بعد التعديل فارغة.", "grade after is empty.")); mark(after, true); }
                if (b !== null && (isNaN(b) || b < 0 || b > 100)) { errors.push(label + t("الدرجة قبل التعديل يجب أن تكون بين 0 و100.", "grade before must be 0–100.")); mark(before, true); }
                if (a !== null && (isNaN(a) || a < 0 || a > 100)) { errors.push(label + t("الدرجة بعد التعديل يجب أن تكون بين 0 و100.", "grade after must be 0–100.")); mark(after, true); }
                if (b !== null && a !== null && !isNaN(a) && !isNaN(b) && a === b) {
                    errors.push(label + t("الدرجة بعد التعديل مساوية للدرجة قبله.", "grade after equals grade before."));
                    mark(after, true);
                }
                if (b !== null && a !== null && Math.abs(a - b) > 20) {
                    warnings.push(label + t("الفرق بين الدرجتين كبير (", "large difference (") + Math.abs(a - b) + ").");
                }

                if (reason && !reason.value) { warnings.push(label + t("لم يُحدد سبب التعديل.", "no reason selected.")); mark(reason, true); }
                if (reason && reason.value === "other" && custom && !custom.value.trim()) {
                    warnings.push(label + t("اكتب سبب التعديل.", "write the reason.")); mark(custom, true);
                }
                if (tool && !tool.value) { warnings.push(label + t("لم تُحدد أداة التقويم.", "no assessment tool selected.")); mark(tool, true); }

                var s = seat && seat.value.trim();
                if (s) {
                    var key = s + "|" + (tool ? tool.value : "");
                    if (seats[key]) {
                        warnings.push(label + t("رقم الجلوس مكرر مع الحالة رقم ", "seat number repeats amendment #") + seats[key] + ".");
                    } else {
                        seats[key] = n;
                    }
                }
            });

            if (duplicate) {
                warnings.push(t("لهذا المعلم استمارة سابقة بنفس رقم الملف (", "This teacher already has a form with the same file number (") +
                    (duplicate.date || duplicate.academic_year) + ").");
            }

            return { errors: errors, warnings: warnings };
        }

        form.addEventListener("submit", function (event) {
            if (event.defaultPrevented) return;
            // إعادة الإرسال بعد اختيار توقيع المعلم: سبق التحقق والتأكيد
            if (form.dataset.sigDone === "1") {
                saveNow();
                try { sessionStorage.setItem(FLAG, KEY); } catch (e) { }
                return;
            }

            var result = validate();

            if (result.errors.length) {
                event.preventDefault();
                errorBox.innerHTML = "<strong>" + t("يرجى تصحيح ما يلي قبل الحفظ:", "Please fix the following before saving:") +
                    "</strong><ul>" + result.errors.map(function (e) { return "<li>" + esc(e) + "</li>"; }).join("") + "</ul>";
                errorBox.hidden = false;
                var first = form.querySelector(".ah-invalid");
                if (first) { first.focus(); first.scrollIntoView({ block: "center", behavior: "smooth" }); }
                return;
            }
            errorBox.hidden = true;

            if (result.warnings.length) {
                var ok = window.confirm(
                    t("تنبيه:\n", "Notice:\n") + result.warnings.join("\n") +
                    t("\n\nهل تريد الحفظ على أي حال؟", "\n\nSave anyway?")
                );
                if (!ok) { event.preventDefault(); return; }
            }

            saveNow();
            try { sessionStorage.setItem(FLAG, KEY); } catch (e) { }
        });

        // إزالة التمييز الأحمر عند التصحيح
        form.addEventListener("input", function (event) {
            if (event.target.classList && event.target.classList.contains("ah-invalid")) {
                event.target.classList.remove("ah-invalid");
            }
        });
    });
})();
