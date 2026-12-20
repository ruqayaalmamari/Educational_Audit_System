# إضافة استمارات العلوم الإنسانية
# وخانة ملاحظات لأدوات التقويم من الخامسة فما بعد

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('forms_library', '0015_new_subject_forms'),
    ]

    operations = [
        migrations.AddField(
            model_name='physicsaudit',
            name='extra_tool_notes',
            field=models.JSONField(blank=True, default=dict, verbose_name='الملاحظات الفنية على بقية أدوات التقويم'),
        ),
        migrations.AlterField(
            model_name='physicsaudit',
            name='subject',
            field=models.CharField(choices=[('physics', 'الفيزياء'), ('chemistry', 'الكيمياء'), ('biology', 'الأحياء'), ('environmental_science', 'علوم البيئة'), ('physics_bilingual', 'الفيزياء – ثنائي اللغة'), ('chemistry_bilingual', 'الكيمياء – ثنائي اللغة'), ('biology_bilingual', 'الأحياء – ثنائي اللغة'), ('advanced_math', 'الرياضيات المتقدمة'), ('basic_math', 'الرياضيات الأساسية'), ('ict', 'تقنية المعلومات'), ('advanced_math_bilingual', 'الرياضيات المتقدمة – ثنائي اللغة'), ('basic_math_bilingual', 'الرياضيات الأساسية – ثنائي اللغة'), ('ict_bilingual', 'تقنية المعلومات والاتصالات – ثنائي اللغة'), ('arabic_language', 'اللغة العربية'), ('islamic_education', 'التربية الإسلامية'), ('social_studies', 'الدراسات الاجتماعية (هذا وطني)'), ('history', 'التاريخ (العالم من حولي)'), ('geography', 'الجغرافيا والتقنيات الحديثة'), ('fine_arts', 'الفنون التشكيلية'), ('music', 'المهارات الموسيقية'), ('school_sports', 'الرياضة المدرسية'), ('english_bilingual', 'اللغة الإنجليزية – ثنائي اللغة'), ('english_core', 'اللغة الإنجليزية – الأساسية (Core)'), ('english_elective', 'اللغة الإنجليزية – الاختيارية (Elective)')], db_index=True, default='physics', max_length=30, verbose_name='المادة الدراسية'),
        ),
    ]
