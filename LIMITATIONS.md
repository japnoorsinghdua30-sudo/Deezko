# Limitations

- Demo histories, venue capacities, service rates, academic demand patterns, and attendance rates are synthetic. Source coverage describes the quality and availability of inputs. QueueLess has no measured campus forecasting accuracy.
- The eight adapters normalize aggregate inputs. Live college feeds, camera streams, roster integrations, payment feeds, and the campus sports reservation system are outside this delivery.
- Booking uses demo resources and a device-tab owner token. There is no campus identity integration, token recovery, or reservation confirmation from IIIT Delhi.
- Community reports are opt-in and pseudonymous. Browser-level rate-limiting can be bypassed by clearing the cookie. Verified reliability needs independent evidence from an authorized aggregate source.
- Hypothetical changes cover whole overlapping 15-minute slots. Published results depend on the inputs, occupancy assumptions, room capacities, service rates, and hours. Unknown inputs can produce unavailable estimates.
- Greedy redistribution can leave visits unassigned even when another assignment order would fit. Inspect the unassigned count alongside peak reduction. The illustrative impact comparison is synthetic.
- The admin token supports authorized source controls, evidence evaluation via API, and demo reset. A multi-user admin directory, per-user roles, and a production audit trail are outside this delivery. Reset applies to the whole active demo database and preserves imported booking records and other authorized observations.
- Use a persistent SQLite directory and a single deployed instance. The private environment preview is tied to this runtime.
