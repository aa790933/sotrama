# خطة تحليل وتنفيذ وثائق ISO في Sotrama Fleet

**تاريخ إعداد الخطة:** 3 ديسمبر 2026
**المصدر الداخلي:** الملفات الموجودة في `iso/maintenance/`
**المستودع:** `aa790933/sotrama` — الفرع `main`
**مرجع التطبيق الحالي:** Frappe v16، ERPNext v16، HRMS v16
**حالة هذه الوثيقة:** خطة تحليل وتصميم وسجل تنفيذ؛ راجع القسم 14 لمعرفة ما نُفّذ وما لم يُختبر بعد.

## 1. الهدف وحدود العمل

الهدف هو تحويل جميع وثائق Maintenance & Logistique الموجودة في مجلد `iso` إلى سير عمل رقمي داخل Sotrama، بحيث:

1. تبقى أسماء الوثائق الفرنسية وأرقامها وعناوينها وترتيب الحقول والجداول والتواقيع كما في النماذج الأصلية.
2. تُدخل المعلومة مرة واحدة في مكانها الصحيح، ثم تظهر في كل النماذج والتقارير المرتبطة بها دون إعادة كتابتها.
3. يكون لكل سجل مصدر بيانات واضح، ومسؤول، وتاريخ، وحالة، وأثر تدقيقي، وصلاحيات حسب الشركة والدور.
4. تكون مخرجات PDF قريبة من الأصل من حيث الصفحة A4، الاتجاه، الهوامش، الترويسة، الجداول، عدد الأسطر المرئية، التواقيع وترقيم الصفحات.
5. تتوافق البنية مع ISO 9001:2026 ومع Frappe/ERPNext/HRMS v16، وتظل قابلة للترقية إلى الإصدارات التالية.

هذه الخطة لا تفترض أن ISO يفرض نموذجاً ورقياً أو اسماً أو ترتيب أعمدة محدداً. أرقام E.MNT وE.LOG وE.MNG وتسمياتها وتخطيطها هي وثائق الشركة المعتمدة؛ نحافظ عليها كما وردت. متطلبات ISO تُستخدم لضبط المعلومات الموثقة والمسؤوليات والنتائج والمراجعة والتحسين.

ISO 9001:2026 يوضح الصياغة ويقوي التركيز على القيادة وثقافة الجودة والمساءلة وإدارة المخاطر والفرص، مع الإبقاء على البنية المنسقة للنظام. لذلك يجب أن تظهر مسؤولية قائد العملية، وقرارات المراجعة، والمخاطر والفرص، والأدلة والنتائج في سير العمل. ولا يعني ذلك إعادة كتابة كل النماذج أو تغيير شكلها. إرشادات الانتقال المنشورة تمنح المؤسسات المعتمدة على إصدار 2015 مهلة انتقال حتى 30 سبتمبر 2029؛ يجب أن يحدد مسؤول الجودة موعد الانتقال الرسمي مع جهة التصديق.

## 2. جرد الملفات الأصلية ونتيجة الفحص

تم العثور على **14 ملفاً**: 13 ملف Word بصيغة DOCX وملف Excel واحد. لم يُعثر في المجلد الحالي على PDF أو ملفات صور منفصلة. توجد صورة مضمّنة داخل كل ملف Word؛ يجب الاحتفاظ بها عند بناء الترويسة المطابقة.

| الملف الأصلي | محتواه الفعلي | تخطيط Word الأصلي |
|---|---|---|
| `E.MNT.01ListeEquipementsMaintenancePréventiveV00.docx` | جدول 5 أعمدة: Item، Désignation، Marque، Référence، Affectation؛ 23 سطراً فارغاً بعد العنوان؛ Date de mise à jour؛ Visa du responsable de maintenance | A4 عمودي، هوامش تقارب 25 مم |
| `E.MNT.02FichéRésuméMaintenancePréventiveV00.docx` | Marque de l’équipement، Modèle؛ جدول Heures d’utilisation / KM parcourus مقابل Changement & vérification à réaliser؛ 17 سطراً فارغاً؛ تاريخ التحديث ومسؤول الصيانة | A4 عمودي، هوامش تقارب 25 مم |
| `E.MNT.03FicheInterventionMaintenanceV00.docx` | Référence، Date؛ اختيار Maintenance curative أو Maintenance préventive؛ Techniciens؛ Désignation et référence du matériel؛ Heure de début؛ Diagnostic؛ Description de la panne ou de l’état؛ Détail des interventions؛ قطع الغيار والمواد والتكلفة؛ Sous-traitance والتكلفة؛ Heure de fin؛ Essai de fonctionnement؛ Visa technicien؛ Visa Chef de projet / Utilisateur | A4 عمودي، هوامش تقارب 25 مم |
| `E.MNT.04FicheDeSuiviEquipementV00.docx` | تعريف المعدة ورقمها؛ سجل Date d’intervention، Technicien، Nature (Prév./Cur.)، Description، Réf# fiche، Pièces de rechange، Heures d’intervention، Sous-traitant، Coût، Observations؛ 7 أسطر بيانات في النموذج | A4 أفقي، هوامش تقارب 25 مم |
| `E.LOG.01Planification LogistiqueV00.docx` | Période؛ 15 يوماً مرقمة؛ لكل مركبة/جرار ثلاث طبقات: V#، itinéraire، immatriculation وOM، conducteur؛ 8 مركبات في Word | A4 أفقي، هوامش تقارب 25 مم |
| `E.LOG.02Fiche Suivi Logistique V00.docx` | Demandeur، Réf# demande interne، Réf# ordre de mission، Matériel logistique & Réf#؛ Chauffeur، Conducteur، Itinéraire De/A؛ نوع العملية Transport/Levage/Manutention/Autre؛ Heure وLieu de départ؛ Réalisation logistique؛ Date & heure de retour؛ Service fait Oui/Non؛ Observations؛ Visa responsable logistique | A4 عمودي، هوامش تقارب 25 مم |
| `E.LOG.03Bon de transfertV00.docx` | Structure/projet، Date؛ Item، Désignation، Réf#، Quantité؛ Nom/prénom du prenant ووظيفته وتوقيعه؛ Visa magasinier؛ قسم رجوع للمخزن يتضمن تاريخ الرجوع واسم/وظيفة/توقيع المعيد وتأشيرة المخزني | A4 عمودي، هوامش تقارب 25 مم |
| `E.LOG.04Bon d'entrée V00.docx` | Structure، Date؛ Item، Désignation، Quantité؛ Nom/prénom du remettant ووظيفته وتوقيعه؛ Visa magasinier | A4 عمودي، هوامش تقارب 25 مم |
| `E.LOG.05 Bon de sortieV00.docx` | Structure، Date؛ Item، Désignation، Quantité؛ Nom/prénom du prenant ووظيفته وتوقيعه؛ Visa magasinier | A4 عمودي، هوامش تقارب 25 مم |
| `E.LOG.06 Demande interneV00.docx` | Structure، Date؛ Nature du besoin: Equipement، Approvisionnement، Prestation، Produit، Sous-traitance، Autre؛ جدول Désignation، Spécifications/exigences، Quantité؛ Visa demandeur؛ Avis responsable hiérarchique؛ Avis responsable de traitement Log/Appros مع Réf arrivée وتحديد طريقة التلبية؛ Avis Directeur général | A4 عمودي، هوامش تقارب 25 مم |
| `E.MNG.11Risques &Opportunités Maintenance.docx` | Processus Maintenance & Logistique؛ جدول Risque، Evaluation، Action، Délai، Responsable، Enregistrement؛ أربعة مخاطر؛ ثلاثة مؤشرات مراقبة؛ Mise à jour 30/06/2026 | A4 أفقي، هوامش تقارب 25 مم |
| `E.MNG.14 Indicateurs & Objectifs Maintenance.docx` | Objectifs، Indicateur de Mesure، Cible، Formule de calcule، Fréquence، Résultats؛ مؤشرا الصيانة بهدف 95% و90%؛ ثلاث كتل نتائج مؤرخة 10/04/2026 و10/07/2026 و15/10/2026 مع التحليل وPilote processus | A4 أفقي، هوامش ضيقة خاصة بالنموذج |
| `Fiche Processus Maintenance & Logistiques.docx` | تعريف العملية S1، الغاية، مجال التطبيق، قائد العملية، الواجهات، الموارد، المؤشرات، بيانات الدخول والخروج، المراجع، 13 نشاطاً ومسؤولياتها ووثائقها، قائمة المعلومات الموثقة E.MNG.15، المخاطر E.MNG.11 | A4 عمودي، هوامش ضيقة خاصة بالنموذج |
| `Planification logistique.xlsx` | ورقة `Tracteurs`: 15 يوماً (الأعمدة 1–15)، 10 مواقع V#1 إلى V#10؛ لكل موقع itinéraire وimmatriculation/OM وconducteur. الورقتان `Feuil2` و`Feuil3` فارغتان. توجد قيم إضافية في العمودين U وV لبعض الصفوف ولم يتضح معناها التشغيلي | ورقة Excel؛ يلزم اعتمادها مع Word بعد تفسير U/V |

### 2.1 بيانات الترويسة المرجعية المستخرجة من Word

هذه هي التسميات التي تظهر فعلياً في ترويسة الوثيقة، وهي المرجع المعتمد لعنوان PDF:

| المرجع | العنوان الحرفي في الترويسة | Version | التاريخ في الترويسة |
|---|---|---:|---|
| E.MNT.01 | Liste des équipements soumis à la maintenance préventive | 00 | غير ظاهر |
| E.MNT.02 | Fiche résumé de maintenance préventive | 00 | غير ظاهر |
| E.MNT.03 | Fiche d’intervention de maintenance | 00 | غير ظاهر |
| E.MNT.04 | Fiche de suivi d’équipement | 00 | غير ظاهر |
| E.LOG.01 | Planification logistique | 00 | غير ظاهر |
| E.LOG.02 | Fiche de suivi d’opération logistique | 00 | غير ظاهر |
| E.LOG.03 | Bon de transfert | 00 | غير ظاهر |
| E.LOG.04 | Bon d’entrée | 00 | غير ظاهر |
| E.LOG.05 | Bon de sortie | 00 | غير ظاهر |
| E.LOG.06 | Demande interne | 00 | غير ظاهر |
| E.MNG.11 | Analyse des risques du processus | 01 | 01/06/2026 |
| E.MNG.14 | Tableau Objectif & Indicateurs Qualité | 00 | 01/06/2026 |
| E.MNG.13 | Fiche Processus | 00 | 01/06/2026 |

تحتوي ملفات Word على أجزاء Header متعددة؛ بعضها فارغ وبعضها يحتوي الترويسة الفعلية. يجب اختيار الـ Header المرتبط بكل Section في ملف Word الأصلي عند المقارنة البصرية. توجد صورة مضمّنة في كل ملف، لذلك لا نعيد رسم الشعار أو رأس الصفحة بالتخمين.

### 2.2 فروق يجب حسمها قبل اعتماد الشكل

- E.LOG.01 في Word يحتوي 8 مركبات، بينما Excel يحتوي 10؛ نعتمد 15 يوماً كما في الاثنين، ويجب تأكيد السعة القياسية: 8 أم 10 أم كل المركبات المطلوبة مع صفحات إضافية.
- E.LOG.01 في Word يكتب `Période`، لكنه لا يحدد حقول الشهر/السنة تفصيلياً. يلزم تعريف تاريخ بداية ونهاية الفترة، وما إذا كانت الأيام 1–15 من الشهر أم 15 يوماً متتالياً.
- العمودان U وV في Excel بلا عناوين ظاهرة. توجد معادلات `U2=SUM(L2:T2)` و`V2=U2/30`، وكذلك `U4=SUM(L4:T4)` و`V4=U4/30`، بينما بقية الخلايا الظاهرة أصفار. يجب فهم سبب جمع L:T (تسعة أعمدة) وقسمة الناتج على 30 قبل إعادة إنتاج أي حساب؛ لا ننقل المعادلات إلى النظام قبل اعتماد معناها.
- E.MNG.14 يحتوي ثلاث كتل نتائج وتحليل وتواريخ، وليس مجرد صف KPI واحد. يجب الاحتفاظ بتاريخ كل مراجعة وتحليلها.
- `Fiche Processus` هي فعلياً `E.MNG.13`, Version 00، بتاريخ 01/06/2026. وهي تشير إلى `E.MNG.15` (Liste des informations documentées / Liste des documents applicables)، لكن الملف غير موجود في المجلد. يُسجّل كوثيقة مرجعية ناقصة، ولا نخترع محتواه أو رقم إصدارها.
- E.MNG.11 تحمل في الترويسة Version 01 بتاريخ 01/06/2026، بينما متن الوثيقة يحتوي `Mise à jour 30/06/2026`. يجب التحقق من سبب اختلاف التاريخين ومن الإصدار المعتمد قبل طباعة نسخة رقمية نهائية.
- لا نغيّر V00 أو نرفع رقم إصدار أي نموذج عند التنفيذ دون اعتماد مسؤول الجودة. النسخة الرقمية الأولى يجب أن تطبع رقم الإصدار الحالي نفسه إذا أكد المسؤول أنه ما زال معتمداً.

## 3. وضع التطبيق الحالي الذي سيُبنى عليه

المراجعة الحالية للمستودع أظهرت:

- `Vehicle` يحتوي هوية المعدة، التسجيل/الرقم الداخلي، الماركة، الموديل، الشركة، الفئة، الموقع، السائق/المشغل، المستودع، و`current_odometer`، كما يحتوي جدول `Vehicle Documents`.
- `Maintenance Job Card` يحتوي طبيعة العمل، المركبة، الشركة، التشخيص، العطل، العمل المنجز، قراءة العداد قبل/بعد، قطع الغيار، العمال، التكاليف، المورد، التوقف، الصور، وربط العطل والجدول.
- `Maintenance Schedule` يدعم حالياً `Calendar` و`Mileage`، مع Job Type وموعد الخدمة السابق والقادم؛ لا يوجد نوع `Operating Hours`.
- `Job Card Labour` يربط Employee ويطلب حالياً `hours` و`rate`؛ يجب تعديل التصميم حتى لا يُفرض سعر ساعة على موظف شهري.
- `Operational Task` يدعم المهمة والمشروع والمركبة والسائق/المشغل والمشرف والوقت المخطط والفعلي والعداد والمسافة؛ لكنه لا يغطي حقول خطة اللوجستيك ومرجع OM وحقول E.LOG.02 كاملة.
- `Breakdown Incident` يدعم العطل والحالة والحل والتوقف والصور وربط بطاقة الصيانة.
- تقريران موجودان: `Fleet Cost Analysis` و`Upcoming Document Expiries`.
- صيغتا الطباعة الموجودتان `Maintenance Job Card Report` و`Vehicle Inspection Report` تستخدمان بنية Print Format Builder v16 (`print_format_builder_beta=1`) وملفات JSON داخل التطبيق.
- مساحة العمل الحالية هي `Sotrama Fleet` وتقارير الأسطول في `Fleet Management Reports`؛ نحتاج إضافة مواضع واضحة للصيانة واللوجستيك والجودة حسب الوظائف التي ستُعتمد.

**فجوة قياس أساسية:** لا يوجد سجل مستقل موحد لقراءات عداد الكيلومترات وساعات المحرك. الاعتماد على حقل `current_odometer` وحده لا يعطي تاريخاً كاملاً قابلاً لإعادة البناء بعد إلغاء مستند أو تصحيح قراءة. هذه الفجوة يجب علاجها قبل اعتماد تقارير الصيانة الوقائية ومؤشرات الأداء.

## 4. تصميم الشكل الموحد للمخرجات

### 4.1 قواعد لا تتغير بين الوثائق

1. الاحتفاظ باسم الوثيقة الفرنسي كما هو، بما في ذلك الحروف والرموز: مثال `FICHE D'INTERVENTION MAINTENANCE`.
2. إظهار المرجع الأصلي في مكانه: `E.MNT.03`، مع Version وDate إذا كانت موجودة في النموذج الأصلي أو في سجل ضبط الوثائق.
3. إعادة استخدام صورة الترويسة المضمّنة في ملفات Word، مع شعار الشركة وبياناتها كما هي بعد التحقق البصري من الأصل.
4. استعمال A4 والاتجاه والهوامش الأصلية لكل نموذج؛ لا نفرض اتجاهاً واحداً على جميع النماذج.
5. مطابقة تسميات الحقول الفرنسية وترتيبها، مع المحافظة على Oui/Non وPrév./Cur. وخيارات النموذج.
6. مطابقة الجداول: أسماء الأعمدة، ترتيبها، الحدود، المحاذاة، المساحات، ومواضع التوقيع.
7. إذا تجاوزت البيانات مساحة صفحة واحدة، يتكرر رأس الجدول في الصفحة التالية، وتبقى التواقيع في نهاية السجل مع رقم الصفحة؛ لا تُقص البيانات ولا تُصغّر حتى تصبح غير مقروءة.
8. في النماذج التي تحتوي أسطراً فارغة ثابتة، تُعرض مساحة بصرية مماثلة عند قلة السجلات، مع السماح بصفحات إضافية عند كثرة البيانات.
9. لا نضيف عناوين إنجليزية إلى النموذج الفرنسي النهائي. تبقى أسماء الحقول داخل Desk بالإنجليزية وفق قرار المشروع، وتُستخدم ترجمات Frappe الرسمية للواجهة الفرنسية؛ أما PDF فيحافظ على النص الفرنسي الأصلي.
10. لا يُعرض حقل فارغ بلا داعٍ، ولا يُحذف عمود مطلوب من الأصل لمجرد عدم توفره حالياً؛ يُعالج مصدره في النموذج أو يُسجل كفجوة.

### 4.2 آلية الطباعة في Frappe v16

- الأساس هو Print Format Editor الجديد الموثق لـ Frappe v16 وما بعده، لأنه يدعم الأقسام والأعمدة والجداول والترويسة والتذييل والشروط وفواصل الصفحات ومعاينة PDF.
- نبدأ بالـ Builder للوثائق العادية، ونستخدم Custom HTML/Jinja داخل صيغة Standard محفوظة في ملفات التطبيق عندما يتعذر على Builder مطابقة جدول مركب أو شبكة الأيام أو مواضع التوقيع بدقة.
- محرّك PDF المعتمد هو Chromium. لا نعتمد على wkhtmltopdf، إذ توثق Frappe إزالته في v17.
- تُحفظ الصيغ القياسية في المستودع وتُختبر ضمن CI؛ لا نعتمد على تعديلات Print Format شخصية على الموقع بوصفها المصدر الوحيد.
- لكل صيغة اختبار PDF فعلي على بيانات نموذجية، مع التحقق من عدد الصفحات، حدود الجدول، الترويسة، التوقيعات، الخطوط الفرنسية، وعدم قطع النصوص.
- لا نغيّر صيغتي الطباعة الحاليتين عشوائياً؛ نستعملهما مرجعاً تقنياً ونحافظ على اختبارات سلامة `format_data` ومطابقة الحقول.

## 5. خريطة كل وثيقة: المكان والبيانات والتنفيذ

### 5.1 E.MNT — Maintenance

| الوثيقة | موضعها الصحيح في التطبيق | مصدر البيانات / الفجوة | المخرج المطلوب |
|---|---|---|---|
| E.MNT.01 Liste des équipements de maintenance préventive | تقرير ضمن Fleet > Maintenance | Vehicle + Vehicle Make + Vehicle Model + موقع/تخصيص المعدة. نحتاج تعريفاً واضحاً لما يقابل `Référence` و`Affectation` في بيانات المركبة؛ لا ننسخ سجلاً مستقلاً | تقرير `Liste des équipements de maintenance préventive` بنفس الأعمدة الخمسة وتاريخ التحديث وتأشيرة المسؤول |
| E.MNT.02 Fiche résumé maintenance préventive | خطة/ملخص الصيانة الوقائية ضمن Fleet > Maintenance | Maintenance Schedule + Maintenance Job Type + Vehicle. إضافة `Operating Hours` وقراءات المحرك. قد نحتاج جدول مهام/تعليمات مصنع إذا كانت عدة تغييرات وفحوصات لكل معدة | نموذج لكل معدة أو موديل يعرض Marque، Modèle، ساعات التشغيل، KM، وتغييرات/فحوصات الصيانة بالترتيب الأصلي |
| E.MNT.03 Fiche intervention maintenance | مستند `Maintenance Job Card` | الموجود يغطي معظم المعلومات. يلزم وقت بداية ونهاية التدخل، عرض Techniciens، اختبار التشغيل، وحقول/سجل تأشيرات الفني ومستخدم المعدة. جعل سعر ساعة العامل اختيارياً مع إبقاء ساعات العمل اختيارية حسب السياسة | Print Format باسم `E.MNT.03 – Fiche d'intervention maintenance` مطابق للأصل، مرتبط ببطاقة التدخل نفسها |
| E.MNT.04 Fiche de suivi équipement | تقرير تاريخ صيانة للمعدة | يجمع Maintenance Job Card وJob Card Labour وJob Card Part وJob Card Other Cost وBreakdown Incident. لا ينشأ سجل تاريخ مكرر | Script Report/مخرج طباعة مخصص باسم `E.MNT.04 – Fiche de suivi équipement`، فلتر المعدة والفترة، الأعمدة العشرة الأصلية، A4 أفقي |

**تعديلات البيانات المقترحة للصيانة:**

- توسيع نوع Maintenance Schedule إلى Calendar وMileage وOperating Hours، مع `interval_hours` و`last_service_hours` و`next_due_hours` والتحقق من عدم رجوع القراءة للخلف.
- إضافة `current_engine_hours` أو قيمة عرض مشتقة إلى Vehicle، وتكون القراءة الأصلية من سجل عدادات مستقل.
- إنشاء DocType `Vehicle Meter Reading` (مستند مستقل قابل للتدقيق) بحقول: Company، Vehicle، Meter Type (Odometer/Engine Hours)، Reading Value، Reading Date/Time، Source، Reference Document، Recorded By، Evidence عند الحاجة. يجب أن يكون الإلغاء أو التصحيح قابلاً لإعادة حساب آخر قراءة من السجلات الصحيحة.
- ربط قراءات Operational Task وMaintenance Job Card بهذا السجل عند الإرسال، ومنع إدخال القراءة نفسها مرتين من المصدر نفسه. إلغاء المستند المصدر يلغي/يبطل القراءة المرتبطة ويعيد حساب القراءة الحالية.
- في E.MNT.03 تضاف أوقات التدخل الفعلية، نتيجة الاختبار، وملاحظات القبول. تُحفظ أسماء الفنيين في جدول العمال الموجود مع جعل `rate` اختيارياً؛ ساعات الفني تُستخدم لقياس الجهد، ولا تعني تلقائياً احتساب أجور العامل الشهري.
- تأشيرات الفني ومستخدم المعدة تكون حقول اعتماد مرتبطة بمستخدم/اسم وتاريخ وقرار، مع إبقاء مساحة التوقيع الورقي في PDF إذا كان ذلك هو إجراء الشركة. لا نعرض بيانات Employee الخاصة لمستخدم الورشة.
- لا تُحسب E.MNT.04 من سجلات ملغاة أو مسودات؛ يجب تعريف ما إذا كانت بطاقة التدخل المكتملة فقط تدخل في التاريخ أم تظهر المسودات بعلامة واضحة.

### 5.2 E.LOG — Logistique

| الوثيقة | موضعها الصحيح في التطبيق | مصدر البيانات / الفجوة | المخرج المطلوب |
|---|---|---|---|
| E.LOG.01 Planification logistique | Fleet > Logistics > `Logistics Plan` | Operational Task هو سجل تنفيذ المهمة، لكنه لا يمثل رأس خطة فترة وجدولاً من 15 يوماً مع صفوف لكل مركبة. إنشاء رأس خطة وفقرات/سطور توزيع مرتبطة بالمهام | شبكة 15 يوماً، وترتيب المركبة إلى itinéraire ثم immatriculation/OM ثم conducteur كما في الأصل؛ دعم 8/10 أو عدد متغير بعد اعتماد السعة |
| E.LOG.02 Fiche suivi logistique | `Operational Task` بعد استكمال حقول اللوجستيك | يضاف رابط الطلب الداخلي ومرجع Ordre de Mission، Demandeur، Matériel logistique، Chauffeur، Conducteur، Itinéraire De/A، نوع العملية، وقت ومكان الخروج والعودة، Service fait، Observations وتأشيرة المسؤول | Print Format باسم `E.LOG.02 – Fiche suivi logistique` من سجل المهمة نفسه |
| E.LOG.03 Bon de transfert | Stock > Stock Entry (Material Transfer) للمخزون؛ Asset Movement للأصل الثابت؛ سجل حركة مركبة/معدة عند الحاجة | لا نستخدم Stock Entry لنقل أصل ثابت أو مركبة لمجرد نقل موقعها. جزء الرجوع للمخزن يمثل حركة عكسية مستقلة مرتبطة بالحركة الأصلية | صيغة E.LOG.03 لعملية التحويل، مع المستلم والمخزني، ورابط/مرجع مستند الرجوع وتاريخه وأطرافه |
| E.LOG.04 Bon d'entrée | Purchase Receipt عند استلام مشتريات؛ Stock Entry (Material Receipt) للاستلام غير المرتبط بشراء | تحديد مصدر الاستلام يحدد المستند المحاسبي والمخزني الصحيح. لا نفرض Purchase Receipt على المرتجعات أو التحويلات | نفس أعمدة Item، Désignation، Quantité والتوقيعات؛ صيغة مناسبة لكل مصدر مع نفس الهوية |
| E.LOG.05 Bon de sortie | Stock Entry (Material Issue) | مستند المخزون هو مصدر الكمية والمادة والمخزن والمشروع عند توفره | نفس جدول Item، Désignation، Quantité مع المستلم وتأشيرة المخزني |
| E.LOG.06 Demande interne | DocType جديد `Internal Request` في Fleet > Logistics، مع ربط مستند ERPNext الناتج | النموذج يجمع احتياجات معدات وشراء منتجات وخدمات ومناولة/مقاولة فرعية وطلبات أخرى؛ Material Request وحده لا يغطي دورة الموافقات العامة | نموذج الطلب الفرنسي مع فئات الحاجة، سطور المواصفات والكمية، مقدم الطلب، المسؤول الهرمي، Log/Appros، مرجع الوصول، طريقة التلبية، والمدير العام |

**تصميم E.LOG.01 وE.LOG.02:**

- إنشاء `Logistics Plan` كرأس فترة (Company، Period From/To، Prepared By، Responsible، Status) وجدول `Logistics Plan Entry` يحتوي تاريخ/يوم الخطة، المركبة، المسار، مرجع OM، السائق/المشغل، ورابط Operational Task.
- يجب أن تنشأ مهمة التنفيذ من سطر الخطة أو ترتبط به؛ لا نُدخل المهمة نفسها في مكانين. يبقى سطر الخطة لتخطيط الفترة، بينما Operational Task يحفظ التنفيذ الفعلي.
- لا نثبت 8 أو 10 مركبات قبل حسم الفرق بين Word وExcel. يمكن للطباعة عرض العدد المتفق عليه ثم إلحاق صفحات/أسطر إضافية عند الحاجة.
- نحتفظ بتسميتي `Chauffeur` و`Conducteur` كحقلين منفصلين إلى أن يحدد مسؤول العملية هل هما شخصان مختلفان أم تسميتان لنفس الدور. لا ندمجهما بالتخمين.
- يجب تعريف معنى `Matériel logistique & Réf#`، وهل المقصود مركبة/معدة من Vehicle أم Item/Equipment من المخزن.

**تصميم E.LOG.03 إلى E.LOG.05:**

- المخزون الاستهلاكي وقطع الغيار: Stock Entry أو Purchase Receipt حسب نوع العملية؛ دفتر المخزون هو سجل الحركة.
- الأصل الثابت المرتبط بـ Asset: Asset Movement يحفظ النقل والإصدار والاستلام وتاريخ الحيازة.
- مركبات Fleet غير المسجلة كأصول ثابتة: نحتاج حركة Fleet مرتبطة بـ Vehicle أو مهمة تشغيلية إذا كانت الشركة تريد سجل تسليم/استلام مستقل.
- رجوع المواد من الموقع لا يغيّر مستند التحويل الأصلي؛ ينشأ مستند عكسي أو حركة إرجاع مرتبطة بالأصل حتى يبقى التاريخ صحيحاً.
- E.LOG.04 قد يحتاج أكثر من صيغة حسب Purchase Receipt أو Material Receipt؛ يجب أن يكون المرجع المطبوع هو رقم المستند الفعلي.

**تصميم E.LOG.06:**

- `Internal Request` يحفظ نوع الحاجة، مقدم الطلب، الهيكل/المشروع، التاريخ، المواصفات والكمية، مراحل الرأي والموافقة، مسؤول المعالجة، مرجع وصول الطلب، قرار التلبية، وسبب الرفض أو التأجيل.
- بعد الموافقة، يُنشأ المستند التنفيذي المناسب ويرتبط بالطلب: Material Request للمواد، ثم RFQ/Purchase Order/Receipt عند الشراء؛ أو Asset Movement/Operational Task لتخصيص المعدات أو الخدمات اللوجستية.
- يجب منع إنشاء مستندات تنفيذية مكررة عند إعادة فتح الطلب أو الضغط على الإجراء مرتين.
- Workflow Frappe مناسب لتسلسل الموافقات، مع صلاحيات على مستوى الشركة وسجل قرار/مستخدم/وقت. تبقى خانات Visa على النموذج عند الحاجة للتوقيع اليدوي.

### 5.3 E.MNG — Management & Process

| الوثيقة | موضعها الصحيح | التصميم المقترح |
|---|---|---|
| E.MNG.13 Fiche Processus Maintenance & Logistiques | Quality Management > Processus | سجل عملية مضبوط الإصدار يضم الغاية، النطاق، Pilote، الواجهات، الموارد، المؤشرات، بيانات الدخول والخروج، المراجع، الأنشطة والمسؤوليات والوثائق المرتبطة. يُطبع بنفس أقسام الأصل وجدول الأنشطة ذي 13 بنداً. |
| E.MNG.11 Risques & Opportunités Maintenance | Quality Management > Process Risks | سجل مخاطر للعملية وجدول إجراءات: Risque، Evaluation، Action، Délai، Responsable، Enregistrement. يُحفظ تاريخ المراجعة ومؤشرات فعالية الإجراء. |
| E.MNG.14 Indicateurs & Objectifs Maintenance | Quality Management > Process Indicators / Reviews | تعريف KPI والهدف والصيغة والتواتر، ثم نتيجة كل فترة وتحليلها وقائد العملية. يجب الاحتفاظ بالكتل التاريخية المؤرخة كما في النموذج. |
| E.MNG.15 Liste des informations documentées | Quality Management > Document Register | وثيقة غير موجودة في المجلد لكنها مرجع صريح داخل Fiche Processus. ننشئ سجل الوثائق المعتمدة بعد تأكيد مسؤول الجودة لأسماء الوثائق والمراجع والإصدارات والاحتفاظ. |

**الاستفادة من ERPNext Quality:**

- يجب فحص DocTypes القياسية Quality Goal وQuality Review وQuality Action على إصدار ERPNext v16.61.0 قبل إضافة بدائل مخصصة؛ Quality Goal/Review يمكن أن يخدما الأهداف والمراجعة الدورية، وQuality Action لإجراءات التصحيح والمنع.
- لا نستخدم Quality Action وحده كسجل مخاطر؛ المخاطر تحتاج حقول التقييم والفرصة والمالك والمهلة والسجل الداعم، لذلك يلزم سجل Process Risk أو آلية قياسية مكافئة بعد فحص الإصدار.
- إذا لم تغطِ Quality Review الحساب الآلي أو الاحتفاظ بتاريخ النتائج والتحليل بالشكل المطلوب، نضيف طبقة Sotrama صغيرة مرتبطة بـ Quality Goal/Review بدلاً من إنشاء منظومة جودة موازية بالكامل.

**المؤشرات الأصلية التي يجب الحفاظ عليها:**

| المؤشر الأصلي | الهدف | التواتر | الصيغة الواردة في الوثيقة | ما يجب حسمه قبل الحساب الآلي |
|---|---:|---|---|---|
| Taux d’efficacité des interventions de maintenance | 95% | Trimestrielle | Nombre d’intervention effectuée / nombre total des interventions | ما تعريف التدخل المنفذ؟ وما المقصود بإجمالي التدخلات: المخططة أم المفتوحة أم المستلمة؟ وكيف تُعامل الإلغاءات وإعادة العمل؟ |
| Taux de respect du planning de maintenance préventive | 90% | Trimestrielle | Interventions réalisées / interventions planifiées | هل تقاس حسب تاريخ الاستحقاق أم تاريخ التنفيذ؟ وكيف تُعامل الصيانة المؤجلة والملغاة؟ |

تظهر في ملف E.MNG.14 نتائج تاريخية مثل 93% و95% ثم 98% و90% ثم 90% و90%، مع تواريخ 10/04/2026 و10/07/2026 و15/10/2026 وتحليل متعلق بتأخر توريد بعض قطع الغيار. تُحفظ هذه كمرجع من الوثيقة الأصلية، ولا تُحمّل تلقائياً كسجلات أداء رسمية قبل اعتماد تفسير الفترات والقيم من قائد العملية.

**مخاطر E.MNG.11 الأصلية:**

1. Manque de matériel / pièce de rechange / consommable.
2. Manque de qualification des techniciens.
3. Manque de moyens logistique.
4. Panne matérielle.

يجب أن يدعم السجل إجراءات مثل مخزون القطع الحرجة، قائمة الموردين، تدريب الفنيين، أدلة صيانة المعدات، برنامج اللوجستيك والصيانة الوقائية، مع مسؤول وموعد وسجل إثبات. مؤشرات المراقبة الأصلية: أيام التوقف بسبب الأعطال، تدخلات الصيانة الفاشلة التي تتطلب إعادة، وأيام توقف الإنتاج بسبب نقص اللوجستيك.

**فجوات القياس:** Breakdown Incident يحتوي downtime بالساعات، لكنه لا يكفي وحده لقياس أيام الإنتاج الضائعة أو إعادة التدخل بسبب فشل الإصلاح. كما أن Operational Task لا يحدد حالياً أيام ضياع الإنتاج بسبب نقص اللوجستيك. يجب إضافة سبب التوقف، أيام الخسارة، رابط العطل/المهمة، ومنع العد المزدوج، بعد اعتماد طريقة القياس مع قائد العملية.

## 6. سجل الوثائق والمواضع الجديدة

المواضع المقترحة في Desk:

```text
Sotrama
└── Sotrama Fleet
    ├── Fleet Operations
    │   ├── Vehicle
    │   ├── Driver
    │   └── Operational Task
    ├── Maintenance
    │   ├── Maintenance Schedule
    │   ├── Maintenance Job Card
    │   ├── Breakdown Incident
    │   ├── Vehicle Meter Reading          [جديد]
    │   ├── E.MNT.01 Liste équipements     [تقرير]
    │   ├── E.MNT.02 Résumé préventif      [تقرير/طباعة]
    │   └── E.MNT.04 Suivi équipement      [تقرير]
    └── Logistics
        ├── Logistics Plan                 [جديد]
        ├── Internal Request               [جديد]
        ├── Operational Task / E.LOG.02
        └── Stock / Asset source documents

Quality Management                       [مساحة عمل جديدة]
├── E.MNG.13 Processus                   [سجل/وثيقة مضبوطة]
├── Process Risks                         [جديد أو تكييف قياسي]
├── Process Indicators / Reviews         [Quality Goal/Review + ربط Sotrama]
├── Quality Actions                      [ERPNext القياسي]
└── Document Register                    [E.MNG.15؛ جديد]
```

هذه خريطة مقترحة وليست أسماء نهائية لكل DocType؛ تُراجع أسماء القوائم والمساحات مع نمط Workspace الحالي قبل تنفيذها. لا نكرر Asset أو Stock أو Employee أو Project أو Supplier أو Warehouse الموجودة في ERPNext/HRMS.

## 7. ضبط الوثائق والإصدارات

يجب أن نميز بين ثلاثة أشياء:

1. **مرجع النموذج** مثل E.MNT.03: هوية الوثيقة التي يراها المستخدم على الورق.
2. **نسخة النموذج** مثل V00: الإصدار المعتمد من نموذج الشركة، ولا تتغير بمجرد تعديل تقني داخلي.
3. **رقم السجل التشغيلي** مثل رقم Maintenance Job Card: يميز كل تدخل أو طلب أو حركة منفردة.

يقترح سجل Document Register (E.MNG.15) حقولاً: Document Reference، Title، Process، Document Type، Current Revision، Status (Draft/Approved/Obsolete)، Effective Date، Owner، Approved By، Review Date، Source File، Retention Rule، Related DocType/Print Format. ويمكن إضافة جدول Revision History يحفظ التغييرات وتاريخها وموافقتها.

لا تكفي Version History في Print Format Editor وحدها لإثبات موافقة الشركة على إصدار نموذج. كما أن إرفاق ملف Word وحده لا يجعل البيانات التشغيلية قابلة للبحث والحساب. نحتفظ بملفات Word الأصلية كمرجع غير قابل للاستبدال، وتصبح بيانات ERPNext مصدر السجلات، ويطبع النظام المرجع والإصدار المعتمدين من سجل الوثائق.

## 8. الصلاحيات والتدقيق والاحتفاظ

- كل مستند تشغيلي يحمل Company ويتحقق من تطابقها مع المركبة والمشروع والمخزن والمستندات المرتبطة.
- التقارير تقرأ السجلات المسموح بها فقط، ولا تعتمد على إخفاء الحقول في الواجهة.
- المرفقات الخاصة ترث صلاحية المستند الأب؛ لا تُتاح روابط عامة أو مشاركة مستقلة تكشف وثائق شركة أخرى.
- Fleet Manager وWorkshop لا يحصلان على قراءة عامة لـ HRMS Employee أو بيانات الاتصال الخاصة؛ يظهر فقط الاسم والبيانات الوظيفية الضرورية وبحسب الصلاحية الحالية.
- عمليات الاعتماد تحفظ صاحب القرار والوقت والقرار والملاحظات. إلغاء مستند مخزني أو صيانة لا يمحو التاريخ؛ يُحفظ الأثر ويُعاد احتساب المؤشرات والعدادات من السجلات الصحيحة.
- يجب أن تستبعد المسودات والملغاة من التقارير الرسمية أو تعرض بعلامة واضحة، مع توثيق قاعدة كل KPI.
- تُراجع صلاحيات الطباعة والتصدير وقراءة المرفقات وتقارير Script Report مع نفس عزل Company الذي طُبق في Fleet.

## 9. خطة التنفيذ المرحلية ومعايير القبول

### المرحلة 0 — تثبيت المرجع واعتماد الاختلافات

**المهام:** اعتماد الملفات الأصلية ونسخها المرجعية، التحقق البصري من الشعار والترويسة والخطوط وحدود الجداول، حسم فرق 8/10 مركبات في E.LOG.01، معنى U/V في Excel، معنى Chauffeur/Conducteur، وE.MNG.15.

**معيار القبول:** سجل وثائق نهائي يضم كل ملف ورقم المرجع والإصدار والمالك والموضع الرقمي، مع قرارات مكتوبة عن الفروقات.

### المرحلة 1 — البنية المشتركة وضبط الوثائق

**المهام:** إنشاء مساحة Quality Management، سجل Document Register وإصداراته، قاموس حقول مشترك، مراجع الطباعة الموحدة، وقواعد Company والصلاحيات والمرفقات.

**معيار القبول:** يمكن معرفة الإصدار المعتمد لكل نموذج، ولا يستطيع مستخدم غير مخول تغيير إصدار أو طباعة وثيقة شركة أخرى.

### المرحلة 2 — الصيانة وسجل المعدة

**المهام:** إنشاء Vehicle Meter Reading؛ إضافة Operating Hours إلى Vehicle وMaintenance Schedule؛ إكمال حقول E.MNT.03؛ جعل تكلفة العامل بالساعة اختيارية؛ إنشاء تقارير E.MNT.01 وE.MNT.02 وE.MNT.04.

**ترتيب التنفيذ الداخلي:** سجل القراءات أولاً، ثم دعم ساعات التشغيل، ثم Job Card، ثم تقارير القائمة والخطة والتاريخ.

**معيار القبول:** يمكن تتبع كل قراءة إلى مصدرها؛ إلغاء المصدر يعيد حساب آخر قراءة؛ لا تُقبل قراءة أقل من قراءة سابقة دون إجراء تصحيح معتمد؛ كل تدخل مطبوع يطابق E.MNT.03؛ وسجل المعدة يجمع تاريخها دون تكرار.

### المرحلة 3 — تخطيط ومتابعة اللوجستيك

**المهام:** إنشاء Logistics Plan ورؤوس الفترات وسطور توزيع المركبات؛ ربط السطر بـ Operational Task؛ استكمال حقول E.LOG.02 وطباعته؛ إضافة تقارير الخطة والمتابعة.

**معيار القبول:** يمكن إعداد خطة 15 يوماً، رؤية المركبة والمسار وOM والسائق، إنشاء المهمة الفعلية منها، ثم طباعة متابعة E.LOG.02 من نفس سجل التنفيذ دون إدخال البيانات مرتين.

### المرحلة 4 — المخازن والتحويلات والطلبات الداخلية

**المهام:** إنشاء صيغ E.LOG.03/04/05 فوق Stock Entry وPurchase Receipt حسب طبيعة الحركة؛ ربط Asset Movement للأصول الثابتة؛ إنشاء Internal Request ومراحل الموافقة والروابط إلى مستندات الشراء/المخزون/التخصيص.

**معيار القبول:** كل كمية مطبوعة تطابق حركة المخزون الفعلية؛ لا يتغير المخزون بمجرد طلب داخلي؛ الرجوع للمخزن حركة مستقلة مرتبطة بالأصل؛ وتُمنع الطلبات أو الحركات المكررة.

### المرحلة 5 — العملية والمخاطر والمؤشرات

**المهام:** إدخال Fiche Processus كوثيقة مضبوطة؛ تهيئة E.MNG.11؛ فحص واعتماد Quality Goal/Review/Action القياسية؛ تعريف حساب KPI وفتراته؛ ربط أيام التوقف وإعادة التدخل ونقص اللوجستيك بمصادر تشغيلية موثوقة.

**معيار القبول:** يمكن تتبع كل هدف إلى تعريف وصيغة ومصدر بيانات ونتيجة فترة وتحليل ومسؤول وإجراء؛ يمكن إعادة حساب النتائج؛ وتُحفظ المراجعات التاريخية دون تعديل صامت.

### المرحلة 6 — مطابقة المخرجات والاختبار النهائي

**المهام:** إنشاء جميع صيغ الطباعة النهائية؛ اختبار A4 Portrait/Landscape والهوامش والترويسة والخطوط الفرنسية والجداول الطويلة والتواقيع؛ اختبار الأدوار والشركات والمرفقات؛ إضافة اختبارات CI للـ DocTypes والصيغ والتقارير والحسابات.

**معيار القبول لكل وثيقة:**

- تطابق اسم ورقم الوثيقة والنسخة المعتمدة.
- تطابق ترتيب التسميات والأعمدة مع Word الأصلي.
- تطابق اتجاه الورق والهوامش والترويسة ومناطق التأشير.
- ظهور البيانات من المصدر الصحيح وعدم تكرارها.
- عدم قص الجداول أو التواقيع عند الانتقال بين الصفحات.
- لا تظهر بيانات شركة أخرى أو بيانات HRMS غير مصرح بها.
- اختبار سجل فارغ، وسجل كامل، وعدة صفحات، ومستند ملغى، ومستند معدل.
- نجاح الاختبارات على Frappe/ERPNext/HRMS v16 المدعومة.

## 10. التوافق مع إصدارات Frappe

آخر الإصدارات المستقرة التي أمكن التحقق من نشرها في 03/12/2026 هي:

| التطبيق | أحدث إصدار منشور تم التحقق منه | تاريخ الإصدار |
|---|---:|---|
| Frappe Framework | v16.62.2 | 3 ديسمبر 2026 |
| ERPNext | v16.62.0 | 2 ديسمبر 2026 |
| HRMS | v16.60.2 | 3 ديسمبر 2026 |

المستودع يعلن نطاق توافق `>=16.60.0,<17.0.0`، بينما خط الأساس الحالي لـ CI هو Frappe v16.60.2 وERPNext v16.60.0 وHRMS v16.60.0. لا نغيّر هذه القيود ضمن تنفيذ سجل العدادات؛ يجب إضافة مصفوفة CI مستقلة على الإصدارات الأحدث بعد التأكد من توافق التطبيقات الثلاثة، مع الإبقاء على اختبار الحد الأدنى المدعوم.

لا نرفع النطاق أو نغيّر إصدار الإنتاج لمجرد صدور إصدار جديد. نثبت التوافق أولاً في CI ثم نحدّث pin الخاص بالاختبار. يجب مراجعة التغييرات الدقيقة في التاجات الرسمية قبل لمس أي API أو Print Format أو Workflow.

## 11. المراجع الرسمية المستخدمة

### ISO

- [ISO 9001:2026 — Quality management systems, Requirements](https://www.iso.org/standard/9001) — الإصدار السادس، منشور 16 سبتمبر 2026.
- [ISO announcement: ISO 9001:2026](https://www.iso.org/news/2026/09/ISO9001-2026) — ملخص التغييرات المنشور 16 سبتمبر 2026.
- [ISO/TC 176: ISO 9001:2026 release and transition guidance](https://committee.iso.org/sites/tc176sc2/home/news/content-left-area/news-and-updates/news-2.html) — نشر 28 سبتمبر 2026 وإرشادات الانتقال.
- [ISO 10013:2021 — Guidance for documented information](https://www.iso.org/standard/10013) — مرجع إرشادي للمعلومات الموثقة؛ لا يوجد في نتائج البحث إصدار منشور أحدث.
- [ISO 19011:2026 — Guidelines for auditing management systems](https://www.iso.org/standard/88984.html) — الإصدار الرابع، مايو 2026.
- [ISO 55001:2024 — Asset management system requirements](https://www.iso.org/standard/83054.html) — مرجع مساعد لإدارة دورة حياة الأصول، وليس بديلاً عن ISO 9001.
- [ISO 55000:2024 — Asset management, overview, principles and terminology](https://www.iso.org/standard/83053.html) — مرجع المصطلحات والمبادئ لإدارة الأصول.
- [ISO 55012:2024 — Guidance on people involvement and competence](https://www.iso.org/standard/82454.html) — مرجع مساعد للكفاءة والمشاركة في إدارة الأصول.
- [ISO 55013:2024 — Guidance on the management of asset data](https://www.iso.org/standard/82455.html) — مرجع مساعد لجودة بيانات الأصول وإدارتها.

### Frappe / ERPNext

- [Frappe v16 Print Format Editor](https://docs.frappe.io/framework/user/en/printing/print-format-editor)
- [Frappe v16 HTML Print Formats](https://docs.frappe.io/framework/user/en/printing/html-print-formats)
- [Frappe v16 PDF Generation](https://docs.frappe.io/framework/user/en/printing/pdf-generation)
- [Frappe v16 Print Settings](https://docs.frappe.io/framework/user/en/printing/print-settings)
- [Frappe v16 DocTypes](https://docs.frappe.io/framework/user/en/basics/doctypes)
- [Frappe v16 child DocTypes](https://docs.frappe.io/framework/user/en/basics/doctypes/child-doctype)
- [Frappe v16 Workflows](https://docs.frappe.io/erpnext/workflows)
- [Frappe v16 permissions](https://docs.frappe.io/framework/user/en/basics/users-and-permissions)
- [Frappe v16 Report Builder](https://docs.frappe.io/framework/user/en/desk/reports/report-builder)
- [Frappe v16 Script Reports](https://docs.frappe.io/framework/user/en/desk/reports/script-report)
- [Frappe v16 translations](https://docs.frappe.io/framework/user/en/translations)
- [ERPNext Material Request](https://docs.frappe.io/erpnext/material-request)
- [ERPNext Stock Entry](https://docs.frappe.io/erpnext/stock-entry)
- [ERPNext Asset overview](https://docs.frappe.io/erpnext/assets/introduction)
- [ERPNext Asset Movement](https://docs.frappe.io/erpnext/asset-movement)
- [ERPNext Asset Maintenance](https://docs.frappe.io/erpnext/asset-maintenance)
- [ERPNext Asset Maintenance Log](https://docs.frappe.io/erpnext/asset-maintenance-log)
- [ERPNext Quality Goal](https://docs.frappe.io/erpnext/quality_goal)
- [ERPNext Quality Review](https://docs.frappe.io/erpnext/quality_review)
- [ERPNext Quality Action](https://docs.frappe.io/erpnext/quality_action)
- [Frappe Framework v16.62.2 release](https://github.com/frappe/frappe/releases/tag/v16.62.2)
- [ERPNext v16.62.0 release](https://github.com/frappe/erpnext/releases/tag/v16.62.0)
- [HRMS v16.60.2 release](https://github.com/frappe/hrms/releases/tag/v16.60.2)
- [Frappe v16.62.2 Database.get_values — locking reads](https://github.com/frappe/frappe/blob/v16.62.2/frappe/database/database.py)
- [Frappe v16.62.2 Document.get_doc(for_update=True)](https://github.com/frappe/frappe/blob/v16.62.2/frappe/model/document.py)
- [HRMS v16.60.2 Vehicle Log controller](https://github.com/frappe/hrms/blob/v16.60.2/hrms/hr/doctype/vehicle_log/vehicle_log.py)
- [HRMS v16.60.2 Vehicle Log DocType](https://github.com/frappe/hrms/blob/v16.60.2/hrms/hr/doctype/vehicle_log/vehicle_log.json)
- [HRMS Vehicle Log — official documentation](https://docs.frappe.io/hr/vehicle-log)

ملاحظات المصدر: Frappe v16 Print Format Editor يدعم الأقسام والأعمدة والجداول الفرعية والجداول المخصصة والترويسة والتذييل والشروط وفواصل الصفحات والمعاينة وسجل النسخ. وتسمح صيغ HTML/Jinja القياسية المحفوظة في Developer Mode بتتبع ملفات الطباعة داخل Git عندما يحتاج النموذج إلى تخطيط لا يستطيع Builder تمثيله بدقة. ERPNext Asset Maintenance وAsset Maintenance Log مخصصان لسجلات الصيانة للأصول المحاسبية؛ لا ننشئ لهما نسخة موازية لكل Vehicle. تبقى صيانة مركبات Fleet في Sotrama، ويستخدم Asset Maintenance فقط إذا اعتمدت الشركة Asset المرتبط كمرجع وحيد لنفس المهمة.

## 12. القرارات المطلوبة من مالك العملية قبل التنفيذ

هذه نقاط تشغيلية لا يمكن استنتاجها بأمان من الملفات وحدها:

1. هل شبكة E.LOG.01 القياسية تشمل 8 مركبات كما في Word أم 10 كما في Excel؟ وما معنى العمودين U وV؟
2. هل الفترة في E.LOG.01 هي أول 15 يوماً من الشهر أم أي 15 يوماً متتالياً؟
3. هل Chauffeur وConducteur شخصان/وظيفتان منفصلتان؟ وما المقصود تحديداً بـ Matériel logistique & Réf#؟
4. هل E.LOG.03 مخصص لنقل مواد المخزن، أم المعدات الثابتة، أم الاثنين؟ يجب اعتماد مسار منفصل حسب نوع الشيء المنقول.
5. ما قواعد احتساب مؤشري E.MNG.14، وبالتحديد المقام والاستثناءات والإلغاءات وإعادة العمل؟
6. كيف تُحسب أيام خسارة الإنتاج في E.MNG.11، ومن يثبتها ويعتمدها؟
7. هل تأشيرات النماذج تبقى توقيعات ورقية على PDF، أم يجب أن تكون موافقات رقمية مع اسم المستخدم والوقت، أم كلاهما؟
8. هل V00 لا تزال النسخة المعتمدة لكل النماذج؟ ومن هو Document Controller / approver؟
9. هل Ordre de Mission مستند مستقل موجود خارج هذا المجلد ويجب ربطه، أم يكفي تسجيل مرجعه في E.LOG.01 وE.LOG.02؟

## 13. حدود هذه المراجعة

- فُحصت ملفات Word وExcel وبنية DocTypes والتقارير وصيغ الطباعة الموجودة في المستودع، مع فحص أسماء الجداول وحقولها واتجاه الصفحات والهوامش.
- لا توجد نسخة PDF معتمدة للمقارنة البصرية pixel-by-pixel؛ يلزم في مرحلة القبول إخراج PDF من Word الأصلي وPDF من Frappe ومقارنتهما جنباً إلى جنب.
- لا يُفترض أن كل معدة في Vehicle هي Fixed Asset محاسبي؛ الربط بـ Asset اختياري، ويجب الحفاظ على مصدر واحد للصيانة وعدم تكرار Asset Maintenance وMaintenance Schedule لنفس العمل.
- لا تُستورد نتائج 2026 الموجودة في E.MNG.14 كبيانات تشغيلية قبل تأكيد الفترات والمعاني.
- كانت هذه الخطة في إصدارها الأول تحليلاً فقط. أُضيف أدناه سجل التنفيذ الفعلي، مع الفصل بوضوح بين ما نُفذ وما لم يُختبر أو لم يُعتمد بصرياً بعد.

## 14. سجل التنفيذ — 03/12/2026

### 14.1 تغييرات نُفذت في طبقة الصيانة

- أضيف `Vehicle.current_engine_hours` لتخزين آخر قراءة معروفة لعداد ساعات تشغيل المعدة.
- أضيف نوع الجدولة `Operating Hours` إلى `Maintenance Schedule` مع `interval_hours` و`last_service_engine_hours` و`next_due_engine_hours`. يتطلب إنشاء الخطة قراءة أساس، ويحسب النظام الاستحقاق التالي، ويمنع تعديل قراءات الخطة بعد تقديمها إلا عبر دورة الصيانة؛ كما يهيئ آخر قراءة للمركبة عند تقديم الخطة.
- أضيفت قراءات قبل/بعد التدخل إلى `Maintenance Job Card`، مع التحقق من عدم تناقص القراءة، وتحديث آخر قراءة للمركبة عند تقديم بطاقة التدخل.
- أضيفت قراءات بداية/نهاية التشغيل إلى `Operational Task`، وتُحدّث قراءة المعدة عند تقديم المهمة المكتملة. لا يُعاد العداد إلى الوراء عند إلغاء سجل تشغيلي لأن العداد المادي لا يرجع.
- أضيفت تنبيهات الصيانة اليومية عند بلوغ `next_due_engine_hours`، مع الحفاظ على توقيع التنبيه السابق للخطط التي لا تستخدم ساعات التشغيل حتى لا تُعاد تنبيهاتها المغلقة بلا سبب.
- أصبح `Job Card Labour.rate` اختيارياً؛ ساعات الفنيين تبقى قابلة للتسجيل دون افتراض أن أجور العمال الشهرية تُحسب بالساعة. السعر الفارغ يعطي تكلفة عمالة صفرية في ملخص التكلفة ولا يمحو ساعات العمل.
- أضيفت حقول وقت بداية/نهاية التدخل ونتيجة/ملاحظات اختبار التشغيل، وأضيفت فئة `Subcontracting` إلى تكاليف بطاقة الصيانة.

### 14.2 نموذج الطباعة التجريبي E.MNT.03

- أضيف Print Format قياسي باسم `E.MNT.03 - Fiche d'intervention de maintenance` داخل `sotrama/tp/print_format/` باستخدام `print_format_builder_beta=1` وA4 Portrait ولغة طباعة فرنسية.
- يستخدم النموذج حقول `Maintenance Job Card` وجداول الفنيين وقطع الغيار، ويستخدم HTML blocks داخل Builder فقط لترجمة قيم الاختيارات إلى الفرنسية وعرض جدول المصاريف؛ وهذا يتبع نمط Frappe v16.61 حيث يعالج مولد Builder حقول HTML المخصصة عبر Jinja sandbox.
- يستخدم `Linked Field` لقراءة immatriculation وmodèle من Vehicle دون نسخهما إلى بطاقة التدخل.
- بقيت خانات التوقيع مطبوعة وفارغة للتوقيع الورقي؛ الاعتماد الرقمي وسجل الموافقات ما زالا قراراً مطلوباً من مالك العملية.
- هذا نموذج أولي تقني وليس نسخة مطابقة معتمدة بصرياً: لم يُنتج PDF من الموقع ولم تتم مقارنته بملف Word الأصلي، كما لم تُعتمد بعد الترويسة/الشعار والهوامش وتكرار رأس الصفحة.

### 14.3 ما لا يزال ناقصاً

- كان سجل `Vehicle Meter Reading` المستقل غير موجود وقت إعداد القسم 14.5؛ أضيف لاحقاً مع ربط مصادر التشغيل والصيانة وسياسة التصحيح في القسم 14.6.
- لم تُنشأ بعد DocTypes `Logistics Plan` و`Logistics Plan Entry` و`Internal Request` و`Process Risk Register` و`Process Profile` و`Controlled Document Register`.
- لم تُنفذ Workspaces الجديدة ولا Quick Lists ولا Shortcuts.
- لم تُنشأ بعد بقية صيغ E.MNT/E.LOG/E.MNG، ويجب عدم تعميم القوالب قبل إخراج PDF ناجح للنموذجين التجريبيين.

### 14.4 التحقق المنفذ وحدوده

- نجح فحص JSON للـ DocTypes وصيغ الطباعة، وفحص بنية `format_data` ومطابقة الحقول والجداول الفرعية في E.MNT.03 مع metadata الموجودة.
- نجح `python -m compileall` للملفات Python المعدلة، و`node --check` لملفات JavaScript المعدلة، و`git diff --check`.
- لم تُشغّل اختبارات Frappe integration أو Bench، ولم يُشغّل الموقع أو migrations؛ لذلك لا يُدّعى أن PDF قد اختُبر فعلياً.
- لم تتوفر أداة Babel/msgfmt في البيئة المحلية للتحقق من تجميع `fr.po`، ويجب أن يغطي ذلك CI.

### 14.5 مراجعة مستقلة وتصحيحات — 03/12/2026

- أثناء مراجعة `MaintenanceSchedule` تبيّن وجود تعريفين للدالة `on_submit` داخل الصنف؛ التعريف الثاني كان يستبدل الأول في Python، ولذلك لم تكن تهيئة `Vehicle.current_engine_hours` من قراءة الأساس تعمل. دُمجت تهيئة العداد وإنشاء الخطة التالية في hook واحد، وعُزز الاختبار ليتحقق من تنفيذ السلوكين.
- في هذه المرحلة كان `Vehicle.current_engine_hours` للقراءة فقط، وأضيف تحقق خادمي لمنع تغييره عبر `save` العادي. عُدّل هذا السلوك لاحقاً في القسم 14.6 حتى يمكن إدخال قراءة افتتاحية في مسودة المركبة، ثم تصبح القيمة للقراءة فقط بعد التقديم ويُحدّثها سجل العدادات.
- عُدلت تعبئة قراءات البداية في JavaScript لتمييز القيمة `0` عن الحقل الفارغ، بدلاً من استخدام truthiness.
- عُدلت تعبئة `Maintenance Job Card` المتبقية لتتعامل مع `current_odometer = 0` مثل أي قراءة صحيحة.
- يستخدم `Vehicle Inspection.modified` المحفوظ لتوقيت قراءة فحص اليوم؛ يؤكد مصدر Frappe v16.60.2 أن `modified` يُحدّث قبل كتابة المستند وتشغيل `on_submit`. هذا التوقيت ثابت عند إعادة المحاولة، بخلاف استدعاء `now_datetime()` داخل hook.
- أضيف اختبار يعيد تنفيذ تسجيل قراءة الفحص ويتحقق من بقاء سجل واحد فقط، ومن تطابق وقت القراءة مع وقت تقديم المستند.
- أضيف خيار `Subcontracting` إلى خيارات عمود `Job Card Other Cost.category` في Print Format تقرير بطاقة الصيانة، لمطابقة خيارات DocType بعد إضافة الفئة.
- أضيفت ترجمات Gettext مطابقة لـ56 تسمية ونصاً وخياراً فرنسياً في Print Format التجريبي `E.MNT.03`؛ هذه نصوص فرنسية أصلية داخل النموذج وليست تعريباً للواجهة الإنجليزية. وأضيفت ترجمات لعشرة رسائل أخرى تخص سجل العدادات وخيارات اختبار الصيانة.
- نجحت الفحوص الثابتة بعد التصحيحات: `compileall` للملفات المعدلة، و`node --check` لملفي JavaScript، وفحص JSON و`format_data` ومطابقة الحقول وخيارات Select في صيغتي الطباعة، وفحص عدم تكرار دوال الأصناف، و`git diff --check`.
- لم تُشغّل اختبارات Frappe integration، ولم يُشغّل Bench أو الموقع أو migrations/install، ولم يُنتج PDF. لذلك تظل صحة دورة المستندات داخل runtime والمطابقة البصرية غير مثبتتين.

### 14.6 سجل موحد لعدادات المركبات والمعدات — 03/12/2026

#### القرار المعماري والدليل

- تمت مراجعة `Vehicle Log` القياسي في HRMS v16.60.2. يطلب Employee، ويحتوي عداد Odometer فقط ولا يحتوي Engine Hours. كما أن `on_cancel` يطرح المسافة المسجلة من قيمة العداد الحالية للمركبة؛ لذلك قد يخفض قيمة أحدث إذا أُلغي سجل قديم بعد إدخال قراءة أحدث. لهذا لا يُستخدم `Vehicle Log` كمصدر تاريخي لعدادات أسطول Sotrama، ويمكن إبقاؤه لوظائف مصاريف المركبات إذا احتاجتها الشركة.
- تم التحقق من Frappe v16.60.2 ومن أحدث Frappe v16.62.2 المنشور في 03/12/2026: `frappe.get_doc(..., for_update=True)` و`frappe.db.get_value/get_values(..., for_update=True)` متاحة، لذلك لا يتطلب منع التزامن API أحدث من خط أساس المشروع.
- أحدث الإصدارات المنشورة عند التحقق: Frappe v16.62.2، ERPNext v16.62.0، HRMS v16.60.2. لم تُرفع قيود المشروع أو إصدارات CI ضمن هذه المهمة؛ يلزم اختبار مصفوفة الإصدارات الأحدث قبل تغيير pins.

#### ما أضيف إلى التطبيق

- أضيف DocType مستقل وقابل للتقديم `Vehicle Meter Reading`؛ ليس Child Table. يسجل المركبة والشركة ونوع العداد (Odometer / Engine Hours) والقيمة والتاريخ والوقت والمصدر والمستخدم الذي سجل القراءة والمستخدم الذي اعتمدها، مع سبب وإثبات اختياريين.
- عند تقديم Vehicle، تُسجل قيم العداد الافتتاحية إن كانت موجودة، بما في ذلك الصفر؛ وتبقى حقول `Vehicle.current_odometer` و`Vehicle.current_engine_hours` قابلة للإدخال في المسودة فقط، ثم تصبح للقراءة فقط بعد التقديم. بعد ذلك تكونان Cache لآخر قراءة فعالة، ويحدّثهما سجل القراءات فقط.
- أضيف Patch ترقية idempotent لالتقاط Snapshot افتتاحي للمركبات المقدمة التي لا تملك أي سجل سابق لنوع العداد. يستخدم `Vehicle.modified` كأفضل تاريخ متاح، ويصرح في السبب بأن تاريخ القراءة الأصلي غير متوفر؛ لا يدّعي استعادة تاريخ لم يكن موجوداً.
- يضيف `Operational Task` و`Maintenance Job Card` قراءة النهاية عند التقديم، كما يسجل `Vehicle Inspection` قراءة Odometer عند التقديم، إلى السجل المركزي. لا يُسجل العداد إذا كانت القراءة فارغة. أضيف `before_cancel` hook لهذه المصادر الأربعة (بما فيها Vehicle) ليستثني `Vehicle Meter Reading` وحده من فحص الروابط القياسي في Frappe؛ بذلك يمكن إلغاء المصدر مع بقاء الحدث المادي وسائر فحوص الروابط فعالة.
- أصبحت `Maintenance Schedule.last_service_engine_hours` و`last_service_odometer` مرجعين لحساب استحقاق الصيانة فقط؛ لا يغيران العداد الحالي للمركبة. أضيف توضيح ذلك إلى الحقول.
- تُرتب القراءات حسب وقتها، وتُرفض أي قراءة تقل عن القراءة السابقة أو تزيد على قراءة لاحقة في التسلسل الزمني. يسمح ذلك بإدخال مستند متأخر زمنياً فقط إذا كان رقمه متسقاً مع القراءات التي قبله وبعده.
- قبل اعتماد القراءة، يُقفل صف Vehicle ثم تُقفل سجلات العداد ذات الصلة وتُعاد مراجعة التسلسل. ويُستخدم `source_key` فريد مبني على المصدر ونوع العداد لمنع إنشاء قراءة مكررة من تقديم المصدر نفسه مرتين. هذا يجعل تحديث مركبة واحدة متسلسلاً حتى عند تقديم مستندين بالتزامن.
- يحفظ الحقل الداخلي `event_order` ترتيب الحدث الأصلي؛ وعند تصحيح قراءة قديمة يرث السجل البديل ترتيبها، فلا ينتقل خطأً إلى نهاية قراءات أخرى لها التوقيت نفسه.
- بيانات القراءة المعتمدة لا تُعدّل ولا تُلغى ولا تُحذف؛ يمكن إضافة/تغيير المرفق الإثباتي بعد التقديم مع تسجيل التغيير في Version. التصحيح ينشئ قراءة بديلة مرتبطة بالأصل، مع تعبئة وقت الأصل مبدئياً وإتاحة تصحيحه، وبنفس نوع العداد، مع سبب إلزامي واعتماد Fleet Manager أو System Manager؛ يبقى الأصل محفوظاً ويُعلّم بأنه استُبدل. ويُرفض التصحيح إذا كسر ترتيب القراءات.
- أضيفت صلاحيات مستقلة: Fleet Manager وSystem Manager يمكنهما إنشاء/اعتماد القراءة اليدوية والتصحيح؛ Workshop يقرأ السجل فقط، وتُنشأ قراءات الورشة تلقائياً من بطاقة الصيانة. يطبق السجل صلاحيات Vehicle الأم على فتح المستندات والقوائم والتقارير، وتبقى مرفقاته خاصة وخاضعة لعزل الشركة.
- أضيف رابط `Vehicle Meter Readings` إلى مساحة عمل Sotrama Fleet وإلى روابط Vehicle.
- أضيفت اختبارات تغطي القراءة الافتتاحية، وقيمة الصفر، وتحديث Cache، والتسلسل، والتصحيح دون حذف الأصل، ومنع التعديل/الإلغاء، وتسجيل قراءات Operational Task وMaintenance Job Card وVehicle Inspection وبقاء القراءة بعد إلغاء كل مصدر، وتكرار المصدر، وعزل الشركة وصلاحيات القوائم.

#### حدود التصميم الحالي

- يفترض السجل أن عداد الكيلومترات وساعات التشغيل لا يتناقصان. لا توجد بعد دورة مستقلة لتبديل عداد تالف أو تصفيره؛ لا يجوز تسجيل قيمة أقل لتجاوز التحقق. إذا كانت الشركة تستبدل العدادات فعلياً، يجب اعتماد إجراء Meter Replacement منفصل قبل تسجيل هذه الحالات.
- حقل تاريخ `Vehicle Inspection` من نوع Date فقط ولا يخزن ساعة الفحص؛ لذلك يُسجل فحص اليوم بوقت تقديم المستند المحفوظ، ويُسجل الفحص التاريخي عند 23:59:59 من يومه. هذا تقدير زمني معلن، وليس وقتاً تاريخياً مؤكداً؛ إذا احتاجت الشركة ترتيباً دقيقاً لفحوص قديمة، يضاف حقل Inspection Time.
- يسجل النظام قراءة النهاية من Operational Task وMaintenance Job Card، ولا ينشئ قراءة تاريخية مستقلة لكل قراءة بداية؛ تبقى قراءات البداية في مستند المصدر للتحقق المحلي، بينما تكون القراءة النهائية هي حدث العداد الذي يحدّث السجل.
- اختبارات Frappe integration لم تُشغّل في بيئة الموقع/Bench ضمن هذه المهمة؛ يجب أن تنفذها GitHub Actions بعد الدفع. لا يُعد نجاح الفحوص الثابتة بديلاً عن اختبار معاملات MariaDB والتزامن والصلاحيات داخل Frappe runtime. لم تتوفر Ruff أو Babel/msgfmt في البيئة المحلية؛ يعتمد التحقق منهما على CI.
