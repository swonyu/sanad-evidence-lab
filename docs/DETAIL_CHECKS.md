# Additional development questions

Each set uses the same 16 fictional policies. Every policy has one question with an expected source and one missing detail in each language. All three sets informed development. One question in set B also appears in the main evaluation. Read the sets separately.

A source hit means the expected policy appears among the first three selected passages. It can still omit a requested fact. A false match means the search selected a passage where the question required abstention. Inspection links do not count as selections.

Run `python3 -m sanad.detail_review` to reproduce these tables from [sets A and B](../data/detail_checks.tsv) and [set C](../data/detail_regression.tsv). Set C includes a reason for each label. No model is used.

| Set | Method | Language | Expected first | Source hits | False matches |
| :--- | :--- | :--- | ---: | ---: | ---: |
| A | bm25 | en | 14/16 | 15/16 | 16/16 |
| A | bm25 | ar | 13/16 | 14/16 | 15/16 |
| A | hybrid | en | 16/16 | 16/16 | 0/16 |
| A | hybrid | ar | 16/16 | 16/16 | 0/16 |
| B | bm25 | en | 15/16 | 15/16 | 15/16 |
| B | bm25 | ar | 10/16 | 12/16 | 10/16 |
| B | hybrid | en | 16/16 | 16/16 | 0/16 |
| B | hybrid | ar | 16/16 | 16/16 | 0/16 |
| C | bm25 | en | 15/16 | 15/16 | 14/16 |
| C | bm25 | ar | 8/16 | 8/16 | 12/16 |
| C | hybrid | en | 16/16 | 16/16 | 0/16 |
| C | hybrid | ar | 16/16 | 16/16 | 0/16 |

## Individual selections

Each cell lists selected IDs in display order. A dash means no source. Bold entries mark a missing expected source or a false match.

| Set | Question | Expected | BM25 | Hybrid |
| :--- | :--- | :--- | :--- | :--- |
| A | How quickly must a lost work phone be reported? | SEC-01 | **-** | SEC-01 |
| A | وين أبلغ إذا انسرق جهازي؟ | SEC-01 | OPS-01, SEC-01 | SEC-01 |
| A | Do I need my manager's permission for remote access? | SEC-02 | SEC-02, DATA-02, HR-02 | SEC-02 |
| A | كم يوم يستمر الوصول عن بعد قبل التجديد؟ | SEC-02 | SEC-02, DATA-02, OPS-02 | SEC-02 |
| A | What must IT verify before resetting a password? | SEC-03 | SEC-03, FIN-02, DATA-02 | SEC-03 |
| A | من يقدر يرجع لي حسابي الموقوف؟ | SEC-03 | SEC-03 | SEC-03 |
| A | Should a photo accompany a damaged shipment report? | OPS-01 | OPS-01, SEC-01 | OPS-01 |
| A | لمن أبلغ إذا تعثر التسليم؟ | OPS-01 | OPS-01, SEC-01 | OPS-01 |
| A | How soon should a customer get an update on a complaint? | OPS-02 | OPS-02, DATA-02 | OPS-02 |
| A | من يوافق على التعويض المالي للعميل؟ | OPS-02 | OPS-02, FIN-02, BUY-01 | OPS-02 |
| A | Are visitors allowed in the warehouse control room? | OPS-03 | OPS-03 | OPS-03 |
| A | هل أحذية السلامة مطلوبة في منطقة التحميل؟ | OPS-03 | OPS-03, DATA-02 | OPS-03 |
| A | When must I submit my expense receipts? | FIN-01 | FIN-01, HR-01, OPS-03 | FIN-01 |
| A | وش المطلوب إذا فقدت إيصال المصروفات؟ | FIN-01 | FIN-01, OPS-01, HR-03 | FIN-01 |
| A | Does Finance pause payment if invoice amounts disagree? | FIN-02 | FIN-02, FIN-01, BUY-01 | FIN-02 |
| A | ما المستندات المطلوبة لمطابقة الفاتورة؟ | FIN-02 | FIN-02, BUY-01 | FIN-02 |
| A | Is manager approval needed before booking domestic travel? | FIN-03 | FIN-03, HR-01, OPS-02 | FIN-03 |
| A | كم الحد الأعلى لتعويض الفندق لليلة الواحدة؟ | FIN-03 | FIN-03 | FIN-03 |
| A | How far ahead should I send my planned leave request? | HR-01 | HR-01, SEC-03, HR-03 | HR-01 |
| A | بكم يوم لازم أقدم طلب الإجازة؟ | HR-01 | HR-01, OPS-02, HR-03 | HR-01 |
| A | Does a paid course need budget approval? | HR-02 | HR-02, FIN-03, OPS-02 | HR-02 |
| A | كم ساعة أقدر أخصص للتعلم كل شهر؟ | HR-02 | **-** | HR-02 |
| A | Who prepares a laptop for a new joiner? | HR-03 | HR-03, FIN-02 | HR-03 |
| A | متى يوقع الموظف الجديد إيصال استلام المعدات؟ | HR-03 | HR-03, OPS-02, FIN-01 | HR-03 |
| A | When do we delete support transcripts? | DATA-01 | DATA-01 | DATA-01 |
| A | كم مدة حفظ محادثات الدعم قبل حذفها؟ | DATA-01 | DATA-01 | DATA-01 |
| A | Can I email customer data to a personal account? | DATA-02 | DATA-02, OPS-02, SEC-03 | DATA-02 |
| A | هل يحتاج المورد إلى موافقة الأمن للوصول للبيانات؟ | DATA-02 | DATA-02, SEC-02, BUY-02 | DATA-02 |
| A | Which documents must a new supplier provide for onboarding? | BUY-01 | FIN-02, BUY-01, HR-03 | BUY-01 |
| A | هل يلزم سجل تجاري لتسجيل المورد؟ | BUY-01 | **-** | BUY-01 |
| A | How many quotes does a purchase of SAR 2000 require? | BUY-02 | BUY-02, FIN-02, FIN-03 | BUY-02 |
| A | هل يمكنني تقسيم المشتريات لتفادي المراجعة؟ | BUY-02 | BUY-02, BUY-01 | BUY-02 |
| A | What is the replacement fee for a stolen company device? | - | **SEC-01, SEC-02** | - |
| A | كم تكلفة استبدال الجهاز المفقود؟ | - | **SEC-01** | - |
| A | Can temporary employees get remote access? | - | **SEC-02, DATA-02, HR-02** | - |
| A | هل يسمح بالوصول عن بعد من خارج المملكة؟ | - | **SEC-02** | - |
| A | Can I reset my account password using a fingerprint? | - | **SEC-03, HR-03, DATA-02** | - |
| A | كم تستغرق استعادة الحساب الموقوف؟ | - | **SEC-03** | - |
| A | What insurance covers damaged shipments? | - | **OPS-01** | - |
| A | ما قيمة التأمين على الشحنة التالفة؟ | - | **OPS-01** | - |
| A | How much compensation is a customer owed for a delayed complaint? | - | **OPS-02, OPS-01, DATA-02** | - |
| A | كم مبلغ التعويض المالي للعميل؟ | - | **OPS-02, FIN-02, BUY-01** | - |
| A | What is the minimum age for warehouse visitors? | - | **OPS-03, DATA-02** | - |
| A | هل يسمح لزوار المستودع بالتصوير؟ | - | **OPS-03, SEC-02** | - |
| A | Which currencies are accepted for expense claims? | - | **FIN-01** | - |
| A | هل يوجد حد أقصى لمصروفات الطعام؟ | - | - | - |
| A | How much VAT applies to a supplier invoice? | - | **FIN-02, BUY-01, DATA-01** | - |
| A | كيف أحسب الضريبة على فواتير الموردين؟ | - | **FIN-02, BUY-01** | - |
| A | What are the hotel reimbursement limits for travel to Paris? | - | **FIN-03** | - |
| A | هل يشمل تعويض الفندق تكاليف الإفطار؟ | - | **FIN-03** | - |
| A | Can I take bereavement leave? | - | **HR-01** | - |
| A | كم يوم إجازة مرضية يحق لي؟ | - | **OPS-02** | - |
| A | What is the annual budget for paid courses? | - | **HR-02, HR-01** | - |
| A | كم ميزانية الدورات المدفوعة لكل موظف؟ | - | **HR-02** | - |
| A | Which laptop brand does a new joiner receive? | - | **HR-03, FIN-02** | - |
| A | كم سعر جهاز الموظف الجديد؟ | - | **HR-03, FIN-02** | - |
| A | How are support transcripts encrypted? | - | **DATA-01** | - |
| A | أين تخزن محادثات الدعم؟ | - | **DATA-01** | - |
| A | How long is the vendor data access approval process? | - | **DATA-02, SEC-02, FIN-03** | - |
| A | ما غرامة نسخ بيانات العملاء إلى البريد الشخصي؟ | - | **DATA-02, OPS-02, BUY-01** | - |
| A | Which portal handles supplier onboarding? | - | **BUY-01, FIN-02** | - |
| A | كم رسوم تسجيل الموردين؟ | - | **BUY-01, FIN-02** | - |
| A | How long are purchase quotes valid? | - | **BUY-02, FIN-02** | - |
| A | متى تنتهي صلاحية عروض أسعار الشراء؟ | - | **BUY-02, SEC-02, FIN-02** | - |
| B | Who should I alert if my work phone was stolen? | SEC-01 | **-** | SEC-01 |
| B | انسرق جهاز الشركة متى لازم أبلغ عنه؟ | SEC-01 | **-** | SEC-01 |
| B | What is the insurance excess for a stolen company device? | - | **SEC-01, SEC-02** | - |
| B | هل تخصمون من راتبي لو ضاع جهاز العمل؟ | - | - | - |
| B | How long does remote access last before renewal? | SEC-02 | SEC-02, DATA-02, HR-01 | SEC-02 |
| B | وش المطلوب لتجديد الوصول عن بعد من ناحية المدة؟ | SEC-02 | **-** | SEC-02 |
| B | Which phone app should I use for remote access authentication? | - | **SEC-02, DATA-02** | - |
| B | ايش المتصفح المطلوب للوصول عن بعد؟ | - | - | - |
| B | Who can restore a suspended account? | SEC-03 | SEC-03, HR-03, DATA-02 | SEC-03 |
| B | هل أرسل رمز التحقق للبوت عند استعادة الحساب؟ | SEC-03 | SEC-03 | SEC-03 |
| B | How long does the service desk take to restore a suspended account? | - | **SEC-03, SEC-01, HR-03** | - |
| B | وش رقم مكتب الخدمة لاستعادة الحساب الموقوف؟ | - | **SEC-03, SEC-01, BUY-01** | - |
| B | What should I attach to a damaged shipment report? | OPS-01 | OPS-01, SEC-01 | OPS-01 |
| B | كم دقيقة عندي عشان أبلغ عن شحنة تالفة؟ | OPS-01 | OPS-01, SEC-01 | OPS-01 |
| B | How many days does a damaged shipment review take? | - | **OPS-01, BUY-02, SEC-02** | - |
| B | وش اسم التطبيق اللي نرفع فيه صورة الشحنة التالفة؟ | - | - | - |
| B | When does the customer need an update on their complaint? | OPS-02 | OPS-02, HR-02, FIN-03 | OPS-02 |
| B | من يوافق على تعويض العميل بعد الشكوى؟ | OPS-02 | FIN-03, OPS-02, OPS-01 | OPS-02 |
| B | What is the maximum compensation for a customer complaint? | - | **OPS-02, OPS-01, DATA-02** | - |
| B | وش رقم الواتس لتقديم شكوى عميل؟ | - | - | - |
| B | Can warehouse visitors enter the control room? | OPS-03 | OPS-03, FIN-01 | OPS-03 |
| B | هل يقدر زائر المستودع يتجول بدون مرافق؟ | OPS-03 | OPS-03 | OPS-03 |
| B | How many visitors can enter the warehouse at once? | - | **OPS-03, FIN-01** | - |
| B | متى ينتهي وقت زيارة المستودع؟ | - | **OPS-03, HR-02** | - |
| B | When will approved expense claims enter the payment batch? | FIN-01 | FIN-01, BUY-01, OPS-03 | FIN-01 |
| B | هل أحتاج موافقة مكتوبة لو ضاع إيصال المصروفات؟ | FIN-01 | FIN-01, FIN-03, HR-03 | FIN-01 |
| B | Which file types can I upload for an expense receipt? | - | **FIN-01, FIN-02, HR-03** | - |
| B | ما الحد الأعلى لعدد إيصالات طلب المصروفات؟ | - | - | - |
| B | What happens if the supplier invoice amount differs from the order? | FIN-02 | FIN-02, BUY-01, OPS-01 | FIN-02 |
| B | وش المستندات الثلاثة لمطابقة فاتورة المورد؟ | FIN-02 | BUY-01, DATA-02, FIN-02 | FIN-02 |
| B | Which currency does Finance use for supplier invoice payments? | - | **FIN-02, BUY-01, FIN-01** | - |
| B | ما غرامة التأخير في سداد فواتير المورد؟ | - | **FIN-02, DATA-02, BUY-01** | - |
| B | What is the nightly hotel cap for a domestic trip? | FIN-03 | FIN-03 | FIN-03 |
| B | مين أراجعه قبل حجز رحلة عمل داخلية؟ | FIN-03 | **-** | FIN-03 |
| B | Which hotels are preferred for domestic business travel? | - | **FIN-03, OPS-02, FIN-01** | - |
| B | كيف أحصل على خصم تذاكر الطيران في رحلات العمل الداخلية؟ | - | - | - |
| B | How much notice do I need before taking planned leave? | HR-01 | HR-01, FIN-03, HR-02 | HR-01 |
| B | وش يتحقق منه المدير قبل الموافقة على الإجازة؟ | HR-01 | HR-01, FIN-03, HR-02 | HR-01 |
| B | Can unused leave be rolled into next year? | - | - | - |
| B | هل أقدر ألغي طلب إجازة بعد الموافقة؟ | - | **HR-01, FIN-03, HR-03** | - |
| B | What do I enter in the learning log? | HR-02 | HR-02, OPS-03, FIN-01 | HR-02 |
| B | كم ساعة شهريا أقدر أخصص للتعلم؟ | HR-02 | HR-02 | HR-02 |
| B | Which learning courses give a completion certificate? | - | **HR-02** | - |
| B | هل أقدر أجمع ساعات التعلم غير المستخدمة لشهر آخر؟ | - | **HR-02, OPS-02** | - |
| B | When do new joiners sign for their equipment? | HR-03 | HR-03, HR-02, OPS-03 | HR-03 |
| B | مين يجهز حساب الموظف الجديد؟ | HR-03 | HR-03, FIN-02 | HR-03 |
| B | Which model laptop does a new joiner get? | - | **HR-03, FIN-02** | - |
| B | كم تبلغ تكلفة استبدال معدات الموظف الجديد؟ | - | **HR-03, FIN-02** | - |
| B | How long can we retain anonymous service metrics? | DATA-01 | DATA-01, SEC-01, SEC-03 | DATA-01 |
| B | بعد كم يوم نحذف محادثات الدعم؟ | DATA-01 | DATA-01, OPS-02 | DATA-01 |
| B | In which region are support transcripts stored? | - | **DATA-01** | - |
| B | ما اسم أداة حذف محادثات الدعم؟ | - | **DATA-01** | - |
| B | What should a vendor request for data access include? | DATA-02 | DATA-02, SEC-02, DATA-01 | DATA-02 |
| B | من يوافق على طلب وصول المورد للبيانات؟ | DATA-02 | DATA-02, FIN-02, HR-03 | DATA-02 |
| B | Which API does a vendor use after data access approval? | - | **DATA-02, SEC-02, HR-02** | - |
| B | كم تكلفة خدمة وصول المورد إلى بيانات العملاء؟ | - | **DATA-02, BUY-01, OPS-02** | - |
| B | Who verifies payment details during supplier onboarding? | BUY-01 | BUY-01, FIN-02, HR-01 | BUY-01 |
| B | وش الأوراق المطلوبة لتسجيل المورد الجديد؟ | BUY-01 | **FIN-02, HR-03, DATA-02** | BUY-01 |
| B | How long does supplier onboarding take? | - | **BUY-01, FIN-02** | - |
| B | كم تدفع الشركة رسوم تسجيل مورد جديد؟ | - | **BUY-01** | - |
| B | How many written quotes for a purchase worth 2000 SAR? | BUY-02 | BUY-02, FIN-03, FIN-02 | BUY-02 |
| B | هل يسمح بتقسيم المشتريات لتفادي المراجعة؟ | BUY-02 | BUY-02, SEC-02, BUY-01 | BUY-02 |
| B | Where is the office for submitting written purchase quotes? | - | **BUY-02, FIN-02, FIN-01** | - |
| B | متى يتم الرد على طلبات الشراء التي تتعدى ألفين ريال؟ | - | **BUY-02, HR-01, SEC-02** | - |
| C | I just noticed my work laptop is missing. Who do I tell and how long do I have? | SEC-01 | **-** | SEC-01 |
| C | توني انتبهت إن لابتوب الدوام ضاع، أبلغ مين وكم عندي وقت؟ | SEC-01 | **-** | SEC-01 |
| C | What number do I call to report a stolen company phone to the IT service desk? | - | **SEC-01, SEC-03, OPS-01** | - |
| C | وش رقم مكتب خدمات التقنية عشان أبلغ عن سرقة جوال الشركة؟ | - | **SEC-01, SEC-03, BUY-01** | - |
| C | My manager approved remote access. Can I use my personal laptop to open the internal document store? | SEC-02 | SEC-02, DATA-02, DATA-01 | SEC-02 |
| C | مديري وافق على الدخول عن بعد، أقدر أفتح مستودع الوثائق الداخلي من جهازي الشخصي؟ | SEC-02 | SEC-02 | SEC-02 |
| C | How far in advance of expiry do I need to apply to renew remote access? | - | **SEC-02, DATA-02, HR-02** | - |
| C | قبل ما تنتهي صلاحية الوصول عن بعد بكم يوم لازم أطلب التجديد؟ | - | **SEC-02, DATA-02, OPS-02** | - |
| C | Can my supervisor reactivate my suspended account or does IT have to do it? | SEC-03 | SEC-03, HR-03, DATA-02 | SEC-03 |
| C | حسابي موقوف، يقدر المشرف يفعّله لي ولا لازم فريق التقنية؟ | SEC-03 | **-** | SEC-03 |
| C | Will my staff badge count as proof of identity for a password reset? | - | **SEC-03, OPS-03** | - |
| C | تكفي بطاقة الموظف لإثبات هويتي إذا طلبت إعادة تعيين كلمة المرور؟ | - | **SEC-03, HR-03, OPS-01** | - |
| C | The shipment arrived damaged and it's safe to take a photo. What should I attach to the incident report? | OPS-01 | OPS-01, SEC-01 | OPS-01 |
| C | وصلت الشحنة تالفة وأقدر أصورها بأمان، وش أرفق مع البلاغ؟ | OPS-01 | **-** | OPS-01 |
| C | After a failed delivery, how soon do we have to try delivering the shipment again? | - | **OPS-01, FIN-02, HR-02** | - |
| C | إذا تعثر تسليم الشحنة، متى لازم نحاول نوصلها مرة ثانية؟ | - | **OPS-01** | - |
| C | Whose approval do I need to offer a customer financial compensation for a complaint? | OPS-02 | OPS-02, FIN-03, HR-02 | OPS-02 |
| C | العميل رفع شكوى ويبي تعويض مالي، موافقة مين أحتاج؟ | OPS-02 | OPS-02, FIN-03, OPS-01 | OPS-02 |
| C | What's the full name of the operations manager who approves compensation for customer complaints? | - | **OPS-02, DATA-02, OPS-01** | - |
| C | وش اسم مدير العمليات المسؤول عن اعتماد التعويض المالي لشكاوى العملاء؟ | - | **OPS-02, DATA-02, FIN-02** | - |
| C | If I escort a warehouse visitor the whole time, can I take them into the control room? | OPS-03 | OPS-03, HR-02, OPS-01 | OPS-03 |
| C | لو أنا مرافق زائر المستودع طول الوقت، أقدر أدخله غرفة التحكم؟ | OPS-03 | OPS-03 | OPS-03 |
| C | Does reception lend safety shoes to warehouse visitors heading into the loading area? | - | **OPS-03, BUY-02** | - |
| C | هل الاستقبال يعير زوار المستودع أحذية سلامة قبل دخول منطقة التحميل؟ | - | **OPS-03** | - |
| C | I lost the receipt for a work expense. What approval do I need to submit the claim? | FIN-01 | FIN-01, SEC-01, FIN-03 | FIN-01 |
| C | ضيعت إيصال مصروف للشغل، وش الموافقة المطلوبة عشان أرفع المطالبة؟ | FIN-01 | **-** | FIN-01 |
| C | If the 15th is a public holiday, which day does the expense payment batch move to? | - | **FIN-01, OPS-01, OPS-02** | - |
| C | إذا وافق يوم ١٥ إجازة رسمية، لأي يوم تتغير دفعة سداد المصروفات؟ | - | - | - |
| C | The supplier invoice total is higher than the purchase order. What does Finance do about payment? | FIN-02 | FIN-02, BUY-01, FIN-01 | FIN-02 |
| C | مبلغ فاتورة المورد أعلى من مبلغ أمر الشراء، وش تسوي المالية بالسداد؟ | FIN-02 | FIN-02, BUY-02, DATA-02 | FIN-02 |
| C | Once a supplier invoice is approved, how many days does Finance have to pay it? | - | **FIN-02, BUY-01, HR-01** | - |
| C | بعد اعتماد فاتورة المورد، كم يوم عند المالية لتسديدها؟ | - | **FIN-02, OPS-02, DATA-02** | - |
| C | What's the most I can claim for one night at a hotel on a domestic business trip? | FIN-03 | FIN-03, OPS-02, FIN-01 | FIN-03 |
| C | عندي رحلة عمل داخل المملكة، كم أعلى مبلغ يعوضوني عنه لليلة وحدة في الفندق؟ | FIN-03 | **-** | FIN-03 |
| C | How much can I claim for meals per day on a domestic business trip? | - | **OPS-02, FIN-03, HR-03** | - |
| C | كم الحد اليومي لتعويض الوجبات في رحلات العمل الداخلية؟ | - | - | - |
| C | Which team should I ask about my annual leave balance and pay? | HR-01 | HR-01 | HR-01 |
| C | إذا أبي أعرف رصيد إجازتي السنوية وأجرها، مع أي قسم أتواصل؟ | HR-01 | HR-01, OPS-01, HR-02 | HR-01 |
| C | What email address should I use to ask People Operations about annual leave pay? | - | **HR-01, HR-03, DATA-02** | - |
| C | وش إيميل شؤون الموظفين للاستفسار عن أجر الإجازة السنوية؟ | - | **HR-01, HR-03, OPS-03** | - |
| C | My manager agreed to my learning plan. Do I still need separate approval for a paid course? | HR-02 | HR-02, FIN-03, OPS-02 | HR-02 |
| C | اتفقت مع مديري على خطة التعلم، هل أحتاج موافقة ثانية إذا الدورة بفلوس؟ | HR-02 | HR-02, OPS-01, FIN-01 | HR-02 |
| C | How much of a paid course fee will the company cover per employee each year? | - | - | - |
| C | كم تتحمل الشركة من رسوم الدورات المدفوعة لكل موظف في السنة؟ | - | **HR-02, BUY-01** | - |
| C | Who opens the equipment request for a new hire and how long before their start date? | HR-03 | HR-03, HR-01, DATA-02 | HR-03 |
| C | بينضم لنا موظف جديد، مين يفتح له طلب المعدات وقبل مباشرته بكم يوم؟ | HR-03 | **-** | HR-03 |
| C | Which laptop model does IT issue to new hires? | - | **HR-03, FIN-02** | - |
| C | وش موديل اللابتوب اللي يجهزه فريق التقنية للموظف الجديد؟ | - | **HR-03, SEC-01, SEC-03** | - |
| C | A support chat has reached 90 days. Should I delete it if an approved investigation hold is still in force? | DATA-01 | DATA-01, OPS-01, FIN-01 | DATA-01 |
| C | مرّ ٩٠ يوم على محادثة دعم وعليها قرار معتمد بتعليق الحذف بسبب تحقيق، أحذفها الحين؟ | DATA-01 | **-** | DATA-01 |
| C | Who has the authority to approve an investigation hold on support transcripts? | - | **DATA-01** | - |
| C | مين له صلاحية اعتماد تعليق حذف محادثات الدعم بسبب تحقيق؟ | - | **DATA-01, SEC-02, FIN-02** | - |
| C | I've listed the owner and purpose in a vendor's data access request. What else goes on the request? | DATA-02 | DATA-02, SEC-02, OPS-02 | DATA-02 |
| C | كتبت اسم المسؤول والغرض في طلب وصول المورد للبيانات، وش باقي أضيف في الطلب؟ | DATA-02 | DATA-02, FIN-01, FIN-02 | DATA-02 |
| C | What's the longest access period I can request for a vendor to use customer data? | - | **DATA-02, SEC-02, OPS-02** | - |
| C | وش أطول مدة أقدر أطلبها لوصول المورد لبيانات العملاء؟ | - | **DATA-02, OPS-02, FIN-02** | - |
| C | When we onboard a supplier, which team independently checks the payment details? | BUY-01 | BUY-01, FIN-02, HR-01 | BUY-01 |
| C | وقت تسجيل مورد جديد، أي فريق يتحقق من بيانات السداد بشكل مستقل؟ | BUY-01 | BUY-01, HR-02, HR-01 | BUY-01 |
| C | Where do I upload the signed confidentiality agreement for supplier onboarding? | - | **BUY-01, FIN-02** | - |
| C | وين أرفع اتفاقية السرية بعد التوقيع لتسجيل المورد؟ | - | - | - |
| C | The purchase comes to exactly SAR 2,000. How many written quotes do I need? | BUY-02 | BUY-02, FIN-03, HR-02 | BUY-02 |
| C | قيمة الشراء ٢٠٠٠ ريال بالضبط، كم عرض سعر مكتوب أحتاج؟ | BUY-02 | **-** | BUY-02 |
| C | Do I use the total before or after VAT to check whether a purchase reaches SAR 2,000? | - | - | - |
| C | عشان أعرف إذا وصلت لحد الشراء البالغ ٢٠٠٠ ريال، أحسب المبلغ قبل الضريبة ولا بعدها؟ | - | - | - |
