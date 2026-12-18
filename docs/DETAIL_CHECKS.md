# Additional development questions

All seven sets informed development. Sets A, B, C, E and F have 64 questions each. Sets D and G each have eight source questions and eight missing details per language. Set G asks one question per policy in each language. One question in set B also appears in the main evaluation. Read the sets separately.

Run `python3 -m sanad.detail_review` to reproduce these tables from [sets A and B](../data/detail_checks.tsv), [set C](../data/detail_regression.tsv), [set D](../data/detail_depth.tsv), [set E](../data/detail_context.tsv), [set F](../data/detail_followup.tsv) and [set G](../data/detail_transfer.tsv). Sets C, E, F and G include label reasons. No model is used.

Set E first scored 42/64 with one candidate per search. The engine selected the expected source in 21/32 cases and correctly withheld evidence in 21/32. Set F first scored 47/64 at the same cutoff, with 24/32 exact selections and 23/32 correct abstentions. At cutoffs of three and five it scored 45/64 because two answers included a second, unrelated citation.

Set G first scored 24/32 with one candidate. It returned the expected source alone in 14/16 cases and correctly withheld evidence in 10/16. With three or five candidates, an extra citation reduced the score to 23/32. Those errors guided further changes. The tables below show current results on the same questions.

## Hybrid search with one candidate

The first two counts use the original question before filtering. They compare the original fusion order with the order after checking policy titles. The last two counts include the detail checks and any retry, still limited to one candidate per search.

| Set | Language | Fusion first | With titles first | Expected source selected | False matches |
| :--- | :--- | ---: | ---: | ---: | ---: |
| A | en | 15/16 | 16/16 | 16/16 | 0/16 |
| A | ar | 15/16 | 16/16 | 16/16 | 0/16 |
| B | en | 16/16 | 16/16 | 16/16 | 0/16 |
| B | ar | 14/16 | 15/16 | 16/16 | 0/16 |
| C | en | 15/16 | 15/16 | 16/16 | 0/16 |
| C | ar | 16/16 | 16/16 | 16/16 | 0/16 |
| D | en | 7/8 | 8/8 | 8/8 | 0/8 |
| D | ar | 7/8 | 8/8 | 8/8 | 0/8 |
| E | en | 15/16 | 15/16 | 16/16 | 0/16 |
| E | ar | 16/16 | 16/16 | 16/16 | 0/16 |
| F | en | 15/16 | 15/16 | 16/16 | 0/16 |
| F | ar | 13/16 | 13/16 | 16/16 | 0/16 |
| G | en | 8/8 | 8/8 | 8/8 | 0/8 |
| G | ar | 7/8 | 7/8 | 8/8 | 0/8 |

## Search with up to three candidates

A source hit means the expected policy appears among the first three selected passages. It can still omit a requested fact. A false match means the search selected a passage where the question required abstention. Inspection links do not count as selections.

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
| D | bm25 | en | 7/8 | 8/8 | 8/8 |
| D | bm25 | ar | 6/8 | 6/8 | 6/8 |
| D | hybrid | en | 8/8 | 8/8 | 0/8 |
| D | hybrid | ar | 8/8 | 8/8 | 0/8 |
| E | bm25 | en | 12/16 | 13/16 | 15/16 |
| E | bm25 | ar | 6/16 | 6/16 | 10/16 |
| E | hybrid | en | 16/16 | 16/16 | 0/16 |
| E | hybrid | ar | 16/16 | 16/16 | 0/16 |
| F | bm25 | en | 13/16 | 13/16 | 11/16 |
| F | bm25 | ar | 6/16 | 6/16 | 8/16 |
| F | hybrid | en | 16/16 | 16/16 | 0/16 |
| F | hybrid | ar | 16/16 | 16/16 | 0/16 |
| G | bm25 | en | 8/8 | 8/8 | 7/8 |
| G | bm25 | ar | 3/8 | 3/8 | 6/8 |
| G | hybrid | en | 8/8 | 8/8 | 0/8 |
| G | hybrid | ar | 8/8 | 8/8 | 0/8 |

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
| D | When does remote access expire if I don't renew? | SEC-02 | SEC-02, DATA-02, OPS-01 | SEC-02 |
| D | How many days before remote access expires do I have to renew? | - | **SEC-02, DATA-02, HR-01** | - |
| D | وش شروط الوصول عن بعد؟ | SEC-02 | SEC-02, DATA-02 | SEC-02 |
| D | هل أقدر أجدد الوصول عن بعد من تطبيق الجوال؟ | - | - | - |
| D | What shoes must visitors wear in the loading area? | OPS-03 | OPS-03, FIN-02, SEC-03 | OPS-03 |
| D | Who issues safety shoes to warehouse visitors? | - | **OPS-03** | - |
| D | هل مسموح لزوار المستودع دخول غرفة التحكم؟ | OPS-03 | OPS-03 | OPS-03 |
| D | هل يسمح لزوار المستودع باستخدام المصعد؟ | - | - | - |
| D | What can I claim for a hotel night on a domestic business trip? | FIN-03 | FIN-03, OPS-02, FIN-01 | FIN-03 |
| D | How much can I claim for airport parking on domestic business travel? | - | **FIN-03, OPS-02, FIN-01** | - |
| D | كم الحد الأعلى لتعويض الفندق في السفر المحلي؟ | FIN-03 | FIN-03 | FIN-03 |
| D | كم بدل التنقل في السفر المحلي؟ | - | **FIN-03** | - |
| D | When should we delete support transcripts? | DATA-01 | DATA-01 | DATA-01 |
| D | Which encryption algorithm protects support transcripts? | - | **DATA-01** | - |
| D | متى يجب حذف نصوص محادثات الدعم؟ | DATA-01 | DATA-01, OPS-03, FIN-02 | DATA-01 |
| D | من يعتمد تعليق حذف محادثات الدعم؟ | - | **DATA-01** | - |
| D | What must I provide for supplier onboarding? | BUY-01 | FIN-02, BUY-01, OPS-02 | BUY-01 |
| D | Where do I upload the signed confidentiality agreement? | - | **BUY-01** | - |
| D | هل شراء بقيمة ٢٠٠٠ ريال يحتاج عرضي أسعار؟ | BUY-02 | BUY-02 | BUY-02 |
| D | هل يغطي حد الشراء ٢٠٠٠ ريال ضريبة القيمة المضافة؟ | - | **BUY-02, FIN-02** | - |
| D | Who do I agree my learning plan with? | HR-02 | HR-02 | HR-02 |
| D | How much can I spend on paid courses each year? | - | **HR-02** | - |
| D | كم ساعة تعلم مسموحة كل شهر؟ | HR-02 | **-** | HR-02 |
| D | هل الدورات المدفوعة تشمل تكاليف السفر؟ | - | **HR-02, FIN-03** | - |
| D | Who approves financial compensation for a customer complaint? | OPS-02 | OPS-02, OPS-01, DATA-02 | OPS-02 |
| D | How long does the operations manager have to approve compensation? | - | **OPS-02, OPS-01, HR-01** | - |
| D | متى لازم نرسل تحديث عن الشكوى؟ | OPS-02 | **-** | OPS-02 |
| D | وش رقم هاتف استقبال شكاوى العملاء؟ | - | **OPS-02, DATA-02** | - |
| D | How much notice do I need to give for planned leave? | HR-01 | HR-01, HR-02, FIN-03 | HR-01 |
| D | How much notice do I have to give before adoption leave? | - | **HR-01, OPS-01, FIN-02** | - |
| D | من يجهز الحساب للموظف الجديد؟ | HR-03 | HR-03, SEC-03, FIN-02 | HR-03 |
| D | ما اسم برنامج الحماية على لابتوب الموظف الجديد؟ | - | **HR-03, FIN-02** | - |
| E | I left my work tablet on a delivery run and only just noticed it's missing. How long do I have from discovery to report the loss? | SEC-01 | **-** | SEC-01 |
| E | I've reported a stolen company laptop to the IT service desk. How soon can I expect a replacement? | - | **SEC-01, SEC-03, HR-03** | - |
| E | توني انتبهت إن جهاز الشركة ضاع مني وأنا في المستودع، لمين أبلغ عن فقدانه؟ | SEC-01 | **-** | SEC-01 |
| E | لقيت جهاز العمل بعد ما رفعت بلاغ فقدان، وش إجراءات إلغاء البلاغ؟ | - | - | - |
| E | My manager approved remote access and I have multi-factor authentication set up. Can I open the internal document store on my personal laptop? | SEC-02 | SEC-02, DATA-02, DATA-01 | SEC-02 |
| E | I'll be working remotely for two months. How many days before my access expires should I submit the renewal request? | - | **SEC-02, DATA-02, HR-01** | - |
| E | أعمل من المنزل على جهاز تديره الشركة. متى تنتهي صلاحية الوصول عن بعد إذا لم أطلب تجديدها؟ | SEC-02 | SEC-02, DATA-02, OPS-01 | SEC-02 |
| E | وافق مديري على وصولي عن بعد، وش اسم تطبيق المصادقة اللي أعتمده على الجوال؟ | - | - | - |
| E | My account was suspended while I was away. Which team has the authority to reactivate it? | SEC-03 | **-** | SEC-03 |
| E | I opened an account recovery ticket with the service desk. Which documents will they accept as proof of identity? | - | **SEC-03, SEC-01, HR-03** | - |
| E | نسيت كلمة المرور وقدمت طلب استعادة الحساب، وش لازم يتأكدون منه قبل ما يغيرونها لي؟ | SEC-03 | SEC-03, SEC-01, HR-03 | SEC-03 |
| E | كم محاولة دخول خاطئة تؤدي إلى إيقاف حساب الموظف؟ | - | - | - |
| E | A carton arrived crushed and the customer wants an answer at the door. Can I promise compensation while the delivery incident is still awaiting review? | OPS-01 | OPS-01, OPS-02, BUY-02 | OPS-01 |
| E | The driver reported a failed delivery to the operations lead this morning. How many more attempts must we make before returning the shipment? | - | **OPS-01, FIN-02, HR-01** | - |
| E | وصلت للعنوان وما قدرت أسلّم الشحنة، كم عندي وقت أبلغ مسؤول العمليات بتعثر التسليم؟ | OPS-01 | OPS-01, HR-02, OPS-02 | OPS-01 |
| E | أرفقت مرجع الشحنة وصورة التلف في البلاغ. كم تستغرق مراجعة حادث التسليم عادةً؟ | - | **OPS-01, SEC-01, BUY-02** | - |
| E | A customer complained about how a driver spoke to them. How quickly do we need to confirm we've received the complaint? | OPS-02 | **-** | OPS-02 |
| E | We've acknowledged the customer complaint and assigned a case owner. What's the deadline for a final resolution? | - | **OPS-02, DATA-02** | - |
| E | أنا المسؤول عن متابعة شكوى العميل وبنقدم له تعويض مالي، موافقة مين نحتاج قبل الصرف؟ | OPS-02 | **-** | OPS-02 |
| E | اعتمد مدير العمليات تعويضاً مالياً عن شكوى عميل. خلال كم يوم يصل المبلغ إلى حساب العميل؟ | - | **OPS-02, OPS-01, OPS-03** | - |
| E | Our supplier's representative has signed in and is wearing a badge. Can I take them into the warehouse control room if I stay with them? | OPS-03 | OPS-03, BUY-01, FIN-02 | OPS-03 |
| E | I'm escorting three visitors around the warehouse tomorrow. Is there a limit on how many visitors one employee can escort at once? | - | **OPS-03, FIN-02** | - |
| E | عندنا زائر للمستودع وبيمر على منطقة التحميل، وش نوع الحذاء اللي لازم يلبسه هناك؟ | OPS-03 | **-** | OPS-03 |
| E | متى يبدأ استقبال زوار المستودع يوم الخميس؟ | - | **OPS-03, OPS-02** | - |
| E | I paid for supplies out of pocket and lost the receipt. What kind of approval do I need to claim the expense without it? | FIN-01 | FIN-01, HR-02, SEC-01 | FIN-01 |
| E | My approved expense claim went into the payment batch on the 15th. How many business days should I allow for the money to reach my bank? | - | **FIN-01, BUY-01, DATA-01** | - |
| E | جمعت إيصالات مصاريف العمل لشهر مارس، وش آخر يوم أقدر أرفع فيه مطالبة هالمصاريف؟ | FIN-01 | **-** | FIN-01 |
| E | أرفع مطالبات المصروفات من الجوال، وش أقصى حجم مسموح لصورة الإيصال؟ | - | - | - |
| E | The supplier invoiced us for SAR 1,850 but the purchase order says SAR 1,800. What happens to payment while the amounts differ? | FIN-02 | FIN-02, BUY-02, BUY-01 | FIN-02 |
| E | Our supplier's invoice now matches the purchase order and delivery receipt. How many days after invoice approval is payment due? | - | **FIN-02, BUY-01, FIN-01** | - |
| E | عندي فاتورة مورد وأمر الشراء، وش المستند الثالث اللي أحتاجه عشان أكمل المطابقة الثلاثية؟ | FIN-02 | **-** | FIN-02 |
| E | اكتشفنا اختلافاً في المبلغ بين الفاتورة وأمر الشراء. من المسؤول عن التواصل مع المورد لتصحيح الفاتورة؟ | - | **FIN-02, DATA-02, BUY-02** | - |
| E | The hotel quoted SAR 620 a night for my domestic work trip. What's the most I can claim per night for the room? | FIN-03 | FIN-03, BUY-02, OPS-03 | FIN-03 |
| E | I'm booking a domestic business trip for next week. What's the daily meal allowance while I'm away? | - | **FIN-03, OPS-02, FIN-01** | - |
| E | مديري وافق على رحلة العمل داخل المملكة، وباقي أبي أرقي الحجز. وش نوع الموافقة اللي أحتاجها للترقية قبل ما أدفع؟ | FIN-03 | **-** | FIN-03 |
| E | سأسافر بسيارتي في مهمة عمل داخلية بعد موافقة المدير. كم ريالاً يُعوض الموظف عن كل كيلومتر؟ | - | **FIN-03, HR-03, HR-02** | - |
| E | A team member has asked for a planned week off next month. What do I need to confirm as their manager before approving it? | HR-01 | HR-02, HR-01, FIN-03 | HR-01 |
| E | I've already been approved for leave next month and need to move it. How much notice is required to change the approved dates? | - | - | - |
| E | ناوي آخذ إجازة مخطط لها بعد شهر، قبل بدايتها بكم يوم عمل على الأقل لازم أقدم الطلب؟ | HR-01 | **-** | HR-01 |
| E | قدمت طلب الإجازة قبل موعدها بأسبوعين، كم يوم عمل عند المدير عشان يرد على الطلب؟ | - | **HR-01, OPS-02, HR-03** | - |
| E | My manager and I agreed on a learning plan that includes a paid workshop. What extra approval do I need for the course fee? | HR-02 | HR-02, FIN-03, OPS-02 | HR-02 |
| E | I used four of my six learning hours this month. Can I carry the remaining two into next month? | - | **HR-02, BUY-02, OPS-02** | - |
| E | خلصت دورة وسجلت موضوعها في سجل التعلم، وش باقي أكتب عن اللي استفدته منها؟ | HR-02 | **-** | HR-02 |
| E | بعد الاتفاق على خطة التعلم مع المدير، ما الحد السنوي لميزانية الدورات المدفوعة لكل موظف؟ | - | **HR-02, HR-01, OPS-03** | - |
| E | We're getting ready for a new hire to start in our warehouse. How far ahead of their first day does People Operations open the equipment request? | HR-03 | HR-03, HR-01, OPS-03 | HR-03 |
| E | I'm starting work remotely next month. Who covers the cost of shipping my new joiner laptop to my home? | - | **HR-03, HR-02, FIN-01** | - |
| E | بأباشر الأسبوع الجاي وفريق التقنية يجهز لي اللابتوب، متى أوقع على إيصال استلام المعدات؟ | HR-03 | HR-03, OPS-02, FIN-01 | HR-03 |
| E | فتحت شؤون الموظفين طلب معدات الموظف الجديد، من أي مكتب يستلم الحاسوب في أول يوم؟ | - | **HR-03, HR-01, OPS-02** | - |
| E | Our monthly support report contains only anonymous, aggregated service metrics. How long can we keep those figures? | DATA-01 | DATA-01, SEC-01, SEC-03 | DATA-01 |
| E | An investigation is still open as the deletion date for a support transcript approaches. Who is authorized to approve a hold? | - | **DATA-01, HR-01, DATA-02** | - |
| E | عندنا محادثات دعم ما عليها أي تعليق للحذف بسبب تحقيق، بعد كم يوم لازم نحذفها؟ | DATA-01 | DATA-01, OPS-02 | DATA-01 |
| E | صدر قرار معتمد بتعليق حذف محادثات الدعم بسبب تحقيق. كم مرة يجب مراجعة قرار التعليق خلال السنة؟ | - | **DATA-01, OPS-01, BUY-02** | - |
| E | I've listed the vendor's purpose, the request owner and the minimum data fields. What date do I still need to put on the access request? | DATA-02 | DATA-02, SEC-02, OPS-02 | DATA-02 |
| E | Our vendor needs read access to shipment data for six months. What's the maximum access period we can request for a vendor? | - | **DATA-02, SEC-02, OPS-01** | - |
| E | اكتملت إجراءات تسجيل المورد ونحتاج نعطيه صلاحية الوصول لبيانات العملاء، أي جهة لازم توافق قبل ما نفتح له الصلاحية؟ | DATA-02 | **-** | DATA-02 |
| E | أرسلنا طلب وصول المورد للبيانات إلى فريق الأمن وحددنا الحقول المطلوبة، كم يوم عمل تستغرق الموافقة؟ | - | **DATA-02, HR-01, HR-03** | - |
| E | Procurement has checked that our new supplier's paperwork is complete. Which team independently verifies the payment details during onboarding? | BUY-01 | BUY-01, FIN-02, HR-03 | BUY-01 |
| E | We're registering a supplier and have its business registration copy. How recent does that copy have to be? | - | **BUY-01, FIN-02, OPS-02** | - |
| E | المورد الجديد أرسل السجل التجاري ووسيلة اتصال الشركة ووصف الخدمة، وش الاتفاقية اللي باقي يوقعها عشان نكمل ملف التسجيل؟ | BUY-01 | BUY-01, FIN-02, HR-03 | BUY-01 |
| E | عند تسجيل مورد جديد، هل يُقبل التوقيع الإلكتروني على اتفاقية السرية؟ | - | - | - |
| E | One order for warehouse shelving comes to exactly SAR 2,000. How many written quotes should I send to Procurement for review? | BUY-02 | BUY-02, OPS-03, FIN-03 | BUY-02 |
| E | I'm sending Procurement two written quotes for a SAR 3,200 purchase. How old can a quote be on the day I submit it? | - | **BUY-02, FIN-01, FIN-03** | - |
| E | بنشتري طابعة للمستودع بـ١٩٥٠ ريال في طلب واحد، مين لازم يوافق على الشراء؟ | BUY-02 | **-** | BUY-02 |
| E | سعر الطلب ١٩٠٠ ريال قبل الضريبة و٢١٨٥ ريال بعدها. هل نحسب حد مراجعة المشتريات على السعر شامل الضريبة؟ | - | - | - |
| F | توني انتبهت إن جوال الشركة انسرق، مين أبلغ وكم معي وقت؟ | SEC-01 | **-** | SEC-01 |
| F | إذا لقيت جهاز العمل بعد ما بلّغت عن فقدانه، كيف أقفل البلاغ؟ | - | - | - |
| F | What happens to my active sign-ins when I report a missing work laptop? | SEC-01 | SEC-01, OPS-03, FIN-01 | SEC-01 |
| F | Does the company charge me for a replacement if my work phone is stolen? | - | - | - |
| F | أقدر أفتح مستودع وثائق الشركة الداخلي من لابتوبي الشخصي؟ | SEC-02 | SEC-02, BUY-01 | SEC-02 |
| F | وين ألقى نموذج تجديد صلاحية الدخول عن بعد؟ | - | - | - |
| F | I have approval to work remotely and a managed company laptop. What kind of authentication do I need for remote access? | SEC-02 | SEC-02, HR-03, DATA-02 | SEC-02 |
| F | Which VPN client should I install for remote access on my company laptop? | - | **SEC-02, DATA-02, HR-03** | - |
| F | حسابي موقوف، يقدر مديري يرجعه ولا لازم أحد من التقنية؟ | SEC-03 | **-** | SEC-03 |
| F | كم محاولة دخول خاطئة مسموحة قبل ما يتوقف حسابي؟ | - | - | - |
| F | Can I give the support chatbot the verification code I just received to get my account back? | SEC-03 | SEC-03, DATA-01, HR-03 | SEC-03 |
| F | Which forms of ID will the service desk accept for a password reset? | - | **SEC-03, SEC-01, BUY-01** | - |
| F | ما قدرت أسلّم الشحنة للعميل، لمين أرفع البلاغ وخلال كم دقيقة؟ | OPS-01 | **-** | OPS-01 |
| F | بعد تعثر التسليم كم مرة نحاول نوصل الشحنة قبل ما نرجعها للمرسل؟ | - | **OPS-01** | - |
| F | A box arrived crushed. Can I promise the customer a payout while the delivery incident is still under review? | OPS-01 | OPS-01, OPS-02, BUY-02 | OPS-01 |
| F | Where should the driver take a damaged parcel after filing the incident report? | - | **OPS-01, SEC-01, HR-02** | - |
| F | استلمنا شكوى من عميل وأكدنا له الاستلام، متى لازم نحدّثه عن وضع الشكوى؟ | OPS-02 | **-** | OPS-02 |
| F | كم يوم عند العميل عشان يعترض على نتيجة الشكوى؟ | - | **OPS-02, OPS-01** | - |
| F | Who needs to sign off on a cash payment to settle a customer complaint? | OPS-02 | OPS-02, BUY-01, OPS-03 | OPS-02 |
| F | How long do we have to resolve a customer complaint in full? | - | **OPS-02, DATA-02** | - |
| F | ضيفنا خلص التسجيل في المستودع ولبس بطاقة الزائر، عادي يكمل الجولة لحاله؟ | OPS-03 | OPS-03, FIN-02 | OPS-03 |
| F | وش أوقات استقبال الزوار في المستودع يوم الخميس؟ | - | **OPS-03, OPS-02** | - |
| F | I'm taking a visitor to the warehouse loading area. What footwear do they need? | OPS-03 | OPS-03, HR-02, FIN-03 | OPS-03 |
| F | How old does a visitor have to be to tour the warehouse? | - | **OPS-03** | - |
| F | ضاعت فاتورة مصروف دفعته للشغل، وش الموافقة اللي أحتاجها عشان أرفع المطالبة بدون إيصال؟ | FIN-01 | **-** | FIN-01 |
| F | إذا وافق آخر يوم لرفع المصروفات عطلة رسمية هل تمتد المهلة لأول يوم عمل بعدها؟ | - | - | - |
| F | I paid for office supplies in April. What's the last day to submit that expense claim? | FIN-01 | **-** | FIN-01 |
| F | Which currency conversion rate should I use on an expense claim for a receipt in euros? | - | - | - |
| F | المبلغ في فاتورة المورد أعلى من اللي في أمر الشراء، وش يصير للسداد؟ | FIN-02 | FIN-02, BUY-02, DATA-02 | FIN-02 |
| F | بعد اعتماد فاتورة المورد بكم يوم يستلم المورد مستحقاته؟ | - | **FIN-02, OPS-02, DATA-02** | - |
| F | I have a supplier invoice and its purchase order. What's the third document I need for the match? | FIN-02 | FIN-02, BUY-01, BUY-02 | FIN-02 |
| F | What email address should vendors use to submit invoices? | - | - | - |
| F | عندي مهمة عمل من الرياض لجدة، آخذ موافقة مين قبل ما أحجز؟ | FIN-03 | **-** | FIN-03 |
| F | كم بدل الوجبات في اليوم للموظف المنتدب داخل المملكة؟ | - | - | - |
| F | I'm comparing hotels for a domestic work trip. What's the most I can claim for one night? | FIN-03 | **-** | FIN-03 |
| F | For a domestic work trip, how much can I claim per kilometre if I drive my own car? | - | - | - |
| F | وش يتأكد منه المدير قبل يوافق على إجازتي المخطط لها؟ | HR-01 | **-** | HR-01 |
| F | كيف أعدّل تاريخ بداية إجازة سبق واعتمدها مديري؟ | - | - | - |
| F | How much notice do I need to give for a planned vacation, in working days? | HR-01 | HR-01, HR-02, FIN-03 | HR-01 |
| F | How many unused vacation days can I carry into next year? | - | - | - |
| F | اتفقت مع مديري على خطة التعلم، كم ساعة أقدر أخصص لها كل شهر؟ | HR-02 | **-** | HR-02 |
| F | هل أقدر أرحّل ساعات التعلم اللي ما استخدمتها للشهر الجاي؟ | - | **HR-02, OPS-02** | - |
| F | I finished a workshop and I'm filling in my learning log. What do I need to record? | HR-02 | HR-02, FIN-03 | HR-02 |
| F | What's the annual training budget per employee for paid courses? | - | **HR-02, HR-01** | - |
| F | متى يوقّع الموظف الجديد على استلام العهدة؟ | HR-03 | HR-03, OPS-02, FIN-02 | HR-03 |
| F | لو الموظف الجديد بيباشر من مدينة ثانية مين يتكفل بتوصيل اللابتوب له؟ | - | - | - |
| F | We've got a new hire starting soon. Who opens the equipment request and how far ahead of their start date? | HR-03 | HR-03, HR-01, DATA-02 | HR-03 |
| F | Can a new hire choose between a Mac and a Windows laptop? | - | **HR-03, FIN-02** | - |
| F | متى نحذف محادثات الدعم إذا ما فيه قرار معتمد بتعليق الحذف للتحقيق؟ | DATA-01 | DATA-01, OPS-01 | DATA-01 |
| F | من يملك صلاحية اعتماد تعليق حذف محادثات الدعم لأغراض التحقيق؟ | - | **DATA-01, SEC-02, FIN-02** | - |
| F | Can we include customer names in our aggregate report on support chats? | DATA-01 | DATA-01, OPS-02, SEC-01 | DATA-01 |
| F | Where are support chat transcripts stored while an investigation hold is in effect? | - | **DATA-01** | - |
| F | حددنا البيانات اللي يحتاجها المورد، موافقة أي جهة لازم ناخذ قبل نعطيه صلاحية الوصول؟ | DATA-02 | **-** | DATA-02 |
| F | كم يوم عمل تستغرق مراجعة طلب وصول المورد للبيانات؟ | - | **DATA-02, OPS-02, OPS-01** | - |
| F | What details should I put on a request to let an outside vendor access our data? | DATA-02 | DATA-02, SEC-02, BUY-01 | DATA-02 |
| F | How often must we audit a vendor's access to customer data? | - | **DATA-02, SEC-02, OPS-02** | - |
| F | عند تسجيل مورد جديد، من يتأكد من اكتمال الأوراق ومن يتحقق من بيانات الدفع؟ | BUY-01 | BUY-01, HR-01, DATA-02 | BUY-01 |
| F | هل نقبل التوقيع الإلكتروني على اتفاقية السرية عند تسجيل المورد؟ | - | **BUY-01, DATA-02, FIN-02** | - |
| F | We're registering a new supplier. What paperwork and contact information should I ask them for? | BUY-01 | **-** | BUY-01 |
| F | How often does a registered supplier need to resubmit its business registration? | - | **BUY-01, FIN-02, FIN-03** | - |
| F | بنشتري طابعة بألف وخمسمية ريال، مين لازم يوافق على الشراء؟ | BUY-02 | **-** | BUY-02 |
| F | هل نحسب ضريبة القيمة المضافة ضمن مبلغ الشراء عند تحديد الحاجة لمراجعة المشتريات؟ | - | - | - |
| F | Our order comes to exactly SAR 2,000. Who reviews it and how many written quotes do I need? | BUY-02 | BUY-02, FIN-03, FIN-02 | BUY-02 |
| F | How recent do the written quotes for a SAR 4,000 purchase have to be? | - | **BUY-02, FIN-03, FIN-02** | - |
| G | توني انتبهت إن جوال الشركة ضاع مني كم عندي وقت أبلغ عنه؟ | SEC-01 | **-** | SEC-01 |
| G | What number do I call to report a missing company phone? | - | - | - |
| G | Can I use my own laptop to open files in the internal document store? | SEC-02 | SEC-02, HR-03 | SEC-02 |
| G | كم مرة أقدر أجدد صلاحية الدخول عن بعد؟ | - | - | - |
| G | مين يقدر يرجع لي حساب الدوام إذا كان موقوف؟ | SEC-03 | **OPS-01** | SEC-03 |
| G | Which forms of ID does IT accept for a password reset? | - | **SEC-03** | - |
| G | Who should I notify if a shipment arrives damaged? | OPS-01 | OPS-01 | OPS-01 |
| G | كم يستغرق فحص الشحنة التالفة بعد ما نرفع البلاغ؟ | - | **OPS-01, SEC-01** | - |
| G | Whose approval do I need to offer a customer money to settle a complaint? | OPS-02 | OPS-02, FIN-03, HR-02 | OPS-02 |
| G | وش أعلى مبلغ نقدر نعوض فيه العميل عن شكواه؟ | - | - | - |
| G | وش نوع الحذاء اللي لازم يلبسه زائر المستودع في منطقة التحميل؟ | OPS-03 | OPS-03 | OPS-03 |
| G | Can warehouse visitors borrow safety shoes at reception? | - | **OPS-03** | - |
| G | إذا ضيعت إيصال مصروفات الدوام وش الموافقة اللي أحتاجها عشان أرفع المطالبة؟ | FIN-01 | **-** | FIN-01 |
| G | What file formats can I use for receipts on an expense claim? | - | **FIN-01** | - |
| G | What does Finance do with the payment if a supplier invoice and the purchase order show different amounts? | FIN-02 | FIN-02, BUY-01, FIN-01 | FIN-02 |
| G | مين مسؤول عن تصحيح فاتورة المورد إذا المبلغ ما طابق أمر الشراء؟ | - | **FIN-02, OPS-01, BUY-02** | - |
| G | عندي رحلة عمل داخل المملكة كم أقصى مبلغ يعوضوني عن ليلة بالفندق؟ | FIN-03 | **-** | FIN-03 |
| G | Does the nightly hotel reimbursement cap include tax? | - | **FIN-03, DATA-01** | - |
| G | What does my manager need to check before signing off on my planned leave? | HR-01 | HR-01, FIN-03, HR-02 | HR-01 |
| G | وين أقدم طلب الإجازة المخطط لها؟ | - | **HR-01, HR-03, DATA-02** | - |
| G | بعد ما أخلص ساعات التعلم وش أكتب في سجل التعلم؟ | HR-02 | HR-02, OPS-02 | HR-02 |
| G | Which app do we use to keep our learning log? | - | **HR-02** | - |
| G | Which team puts in the equipment request for a new hire? | HR-03 | HR-03, FIN-02, SEC-03 | HR-03 |
| G | من وين يستلم الموظف الجديد لابتوب الدوام؟ | - | **HR-03, FIN-02** | - |
| G | متى نحذف محادثات الدعم إذا ما فيه تحقيق يوقف الحذف؟ | DATA-01 | DATA-01, OPS-01, FIN-02 | DATA-01 |
| G | Who can approve a hold on deleting support chats for an investigation? | - | **DATA-01** | - |
| G | Who has to sign off before we give a vendor access to our data? | DATA-02 | DATA-02, SEC-02, OPS-03 | DATA-02 |
| G | وش أطول مدة نقدر نعطي فيها المورد صلاحية الوصول للبيانات؟ | - | **DATA-02, SEC-02, FIN-02** | - |
| G | When we onboard a supplier, which team double-checks the payment details? | BUY-01 | BUY-01, FIN-02, HR-01 | BUY-01 |
| G | وش القنوات المعتمدة للتحقق من بيانات السداد وقت تسجيل مورد جديد؟ | - | **BUY-01, FIN-01, HR-02** | - |
| G | إذا قيمة طلب الشراء ألفين ريال بالضبط كم عرض سعر مكتوب نحتاج؟ | BUY-02 | **-** | BUY-02 |
| G | Do we use the amount before or after VAT to check if a purchase needs two quotes? | - | **BUY-02, OPS-01, FIN-02** | - |
