# Faster start, and no jump of the startup logo

- Why: owner's phone recording of 25 December (installed app, 864 x 1920): the logo appears about 27 CSS px too high for four frames, and the app opens about 3.5 s after the page takes over from Android.
- Jump: Chrome lays the first frames out 56 px shorter, and `50lvh` is shorter there too. `boot-start.js` remembers the final window height on the device and centres the logo on it from the first frame. The first start after this change can still jump once.
- Speed: `auth.js` loads first and requests the member's feed while styles and `app.js` still load. The app joins the running request or takes over a finished one; it is used once and dropped after 15 seconds. It is bound to the session that asked: after an account switch, sign-out or token change it is not handed over. A failed early request leaves the normal path untouched.
- Animation: when the data is ready before the ball lands, the rest of its flight plays twice as fast.
- Measured on a simulated phone (80 ms latency, about 10 Mbit/s, CPU three times slower, feed after 1 s, warm cache, median of 5): data ready 2,016 -> 1,656 ms, app shown 2,757 -> 2,220 ms. Not verified on a phone.
- Signed out with an empty cache, same simulation: first paint 556 -> 580 ms, sign-in shown 2,701 -> 1,936 ms.
- Unchanged: requests, access rules, sign-in and what is shown. No private data is stored on the device, only the window height.
- Rollback: revert this commit.
