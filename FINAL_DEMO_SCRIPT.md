# Three-minute QueueLess demonstration

Start the seeded app and open the home page. Use a fresh demo database or run **Reset demo data** from the Admin Dashboard with the private admin token. Select **Experience Demo**. The guide uses a fixed synthetic campus date and time.

| Time | Action | Narration |
| --- | --- | --- |
| 0:00–0:25 | Open Campus Overview and select College Mess. | “QueueLess shows crowd forecasts for five facilities. The demonstration uses synthetic campus data. The forecast combines recurring history and recent aggregate inputs in 15-minute slots.” |
| 0:25–0:55 | Move to Smart Visit Planner. Submit the 12:30 PM–2:00 PM window for a 20-minute meal. | “The planner picks 1:15 PM. I wait four minutes and finish at 1:39 PM. That saves eight minutes of waiting and leaves a 21-minute buffer.” |
| 0:55–1:10 | Open **Infeasible arrivals** and point to 1:45 PM. | “The shorter wait at 1:45 PM still finishes at 2:07 PM, after the deadline.” |
| 1:10–1:45 | Open the What-if Simulator. Run Club event, then pick Early lecture release or Canteen closure. | “The same core algorithm moves the visit to 1:30 PM with a seven-minute wait for the club event. Early release leaves the plan at 1:15 PM and four minutes. The Canteen closure diverts people to the mess and moves the best visit to 12:30 PM with a 12-minute wait.” |
| 1:45–2:15 | Open Sports Booking. Choose an activity and a slot and create a booking. Cancel it from the same tab. If today's slots have ended, pick tomorrow. | “This demo booking checks overlapping reservations. A booking changes both reserved inventory and predicted attendance, and cancellation releases both.” |
| 2:15–2:45 | Open Crowd Optimization. Show the slide comparison and run a fresh 15-minute scenario. | “The illustrative 240 visits go from an 80-person peak to 50. The live optimization respects visit windows and capacity and shows visits that could not be assigned.” |
| 2:45–3:00 | Open Technical Innovation. | “Local Python algorithms perform fusion, forecasting, planning, and optimization. The application runs with SQLite and requires no generative AI service.” |

All times are in Asia/Kolkata. The presentation comparison and simulated forecast effects illustrate behavior without implying measured campus outcomes.
