# utils/scheduled.py
# Scheduled tasks for background processing (currently disabled)
#
# To enable, install apscheduler, uncomment the code in start_scheduler(),
# and call start_scheduler(db) from app startup.

import atexit

scheduler = None


def start_scheduler(db):
    """Initialize and start the background scheduler."""
    global scheduler

    # Uncomment to enable scheduled tasks:
    # from apscheduler.schedulers.background import BackgroundScheduler
    #
    # scheduler = BackgroundScheduler()
    # scheduler.add_job(..., 'interval', minutes=1, args=[db])
    # scheduler.start()
    # atexit.register(lambda: scheduler.shutdown())
    pass


def stop_scheduler():
    """Stop the background scheduler if running."""
    global scheduler
    if scheduler:
        scheduler.shutdown()
        scheduler = None
