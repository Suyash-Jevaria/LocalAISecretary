@echo off
rem Run this AFTER you've connected Google Calendar and Gmail in n8n (see GUIDE.md, step 3).
rem It turns on the event reminders and the important-email alerts.
cd /d "%~dp0"
docker compose exec -T n8n n8n publish:workflow --id=SecReminders0001
docker compose exec -T n8n n8n publish:workflow --id=SecEmailAlerts01
echo.
echo Done. Event reminders and email alerts are now on.
pause
