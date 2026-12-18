# Dataset provenance

Every policy, organization name, number and question in this folder was authored for this demonstration. Waha Logistics is a fictional example, not a client. These are not Saudi regulations or legal advice. The small synthetic fixture set is deliberately inspectable and is NOT a held-out independent benchmark. It can detect regressions but cannot establish production quality, language coverage or security. Keep dev examples separate from future independently annotated real evaluation sets.

[Sets A and B](detail_checks.tsv) keep their original source labels. [Set C](detail_regression.tsv) preserves 64 later synthetic questions, expected sources and reasons. It was scored against `59501cc` before its failures were used to revise the hybrid checks. The dash in these files means the handbook lacks the requested detail. Use `python3 -m sanad.detail_review` to compare both methods without a model.
