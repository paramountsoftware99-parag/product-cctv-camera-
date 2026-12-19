# Troubleshooting

| Problem | Likely cause | What to do |
|---|---|---|
| Camera tile says "Permission denied" / black | Browser blocked the camera, or the site is not HTTPS | Click the camera icon in the address bar → Allow. Use the https:// address. Close other apps using the camera. |
| Phone camera stops after a while | Screen locked or browser in background | Keep the page open and the screen on. For 24/7 use an IP camera or the Device Gateway. |
| *Test Connection* fails for a CCTV camera | Wrong IP/port/path/password, or server cannot reach the camera's network | Check the RTSP URL in VLC (Media → Open Network Stream) from a computer on the same network. If the server is in the cloud, use the Device Gateway. |
| Discovery finds nothing | Server is on a different network, ONVIF disabled on the camera, firewall | Enable ONVIF in the camera's settings; run discovery via the gateway's network; add the camera manually. |
| Camera shows *Offline* while monitoring | Stream dropped | The worker reconnects automatically every few seconds. Check camera power/network; see Reports → Device Connection. |
| Product shows *Pending* after adding images | Images are not learned until you train | AI Chatbot Training → Product / Object Training → *Train*. |
| Training *Failed* | No readable images, or provider not configured | Read the error on the job, fix (add clearer images / configure provider), press *Retry*. |
| Products identified as *Unknown* | Too few or poor reference images; threshold too high; lighting differs | Add 5–10 photos per product from different angles under the shop's lighting, retrain; lower the confidence threshold slightly in Stock Calculation rules. Assign unknown objects to products and retrain. |
| Laptop camera never counts | Products not trained, or product too small/dark in the box | Train first (tile says "No trained products yet"); fill the box with the product; improve light; check the tile switch is Stock In/Out, not Review. |
| Laptop camera says "Not sure" | Match below the confidence threshold | Add photos taken with this camera and retrain, or lower the confidence threshold a little in Stock Calculation. |
| START-STOCKSENSE says Docker is not running | Docker Desktop closed | Open Docker Desktop, wait for "running", double-click START again. |
| Port 8080 already in use | Another program uses it | Change `WEB_PORT=8090` in `./.env` (and the two `localhost:8080` lines in `backend/.env`), start again. |
| Stock counted twice | Lines/zones too wide, cooldown too short | Draw an entry/exit line across the passage, raise cooldown and minimum duration in Stock Calculation rules. |
| Nothing counted | No counting zone/line, monitoring off, worker not running | Draw areas; press Start; check the *Background worker* banner on Super Admin → Technology. |
| "Plan limit reached" | Company's subscription limit for products/cameras/users | Super Admin → Companies → edit limits. |
| Locked out after wrong passwords | 5 failed attempts lock the account for 15 minutes | Wait, or ask an admin to reset the password. |
| No low-stock email | Product has no reorder level, stock didn't cross it, alerts off, or SMTP not set | Set *Reorder level* on the product; check *Low-stock email alerts* in Stock Calculation rules; configure SMTP. One email is sent each time stock falls to the level. |
| Technology page says a worker is stopped / "degraded" | A worker process crashed or shard settings differ | `docker compose ps`; restart it. All workers need the same `WORKER_SHARD_COUNT` and distinct `WORKER_SHARD_INDEX`. |
| Reset email never arrives | SMTP not configured | Set `NOTIFICATION_PROVIDER=smtp` and SMTP values (DEPLOYMENT_GUIDE.md). |
| Saved camera passwords stop working after moving servers | Different `ENCRYPTION_KEY` | Restore the original `ENCRYPTION_KEY` value. |
| API won't start: database error | DB not running or wrong `DATABASE_URL` | `docker compose ps`, check `DB_PASSWORD` matches in both `.env` files. |

Logs: `docker compose logs -f api` and `docker compose logs -f worker`.
