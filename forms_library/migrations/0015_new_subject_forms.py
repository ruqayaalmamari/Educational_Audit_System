# إضافة استمارات الرياضيات وتقنية المعلومات (عربي وثنائي اللغة)
# وخانة ملاحظات لأداة التقويم الرابعة

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('forms_library', '0014_physicsaudit_academic_year'),
    ]

    operations = [
        migrations.AddField(
            model_name='physicsaudit',
            name='tool_4_notes',
            field=models.TextField(blank=True, default='', verbose_name='الملاحظات الفنية على أداة التقويم الرابعة'),
        ),
        migrations.AlterField(
            model_name='physicsaudit',
            name='subject',
            field=models.CharField(choices=[('physics', 'الفيزياء'), ('chemistry', 'الكيمياء'), ('biology', 'الأحياء'), ('environmental_science', 'علوم البيئة'), ('physics_bilingual', 'الفيزياء – ثنائي اللغة'), ('chemistry_bilingual', 'الكيمياء – ثنائي اللغة'), ('biology_bilingual', 'الأحياء – ثنائي اللغة'), ('advanced_math', 'الرياضيات المتقدمة'), ('basic_math', 'الرياضيات الأساسية'), ('ict', 'تقنية المعلومات'), ('advanced_math_bilingual', 'الرياضيات المتقدمة – ثنائي اللغة'), ('basic_math_bilingual', 'الرياضيات الأساسية – ثنائي اللغة'), ('ict_bilingual', 'تقنية المعلومات والاتصالات – ثنائي اللغة')], db_index=True, default='physics', max_length=30, verbose_name='المادة الدراسية'),
        ),
    ]
