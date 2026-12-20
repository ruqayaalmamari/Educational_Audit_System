from django.db import migrations


# حذف استبانة التغذية الراجعة (أُلغيت بطلب المستخدم)
class Migration(migrations.Migration):
    dependencies = [("dashboard", "0010_feedback")]

    operations = [migrations.DeleteModel(name="FeedbackResponse")]
