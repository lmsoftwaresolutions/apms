"""Optional site program for a terminal that cannot reach APMS.

Run it only where the terminal has no internet path, or the site link drops.
Devices that already push to APMS do not use this program. It queues punches
and uploads them later. It does not pair punches or read biometric templates.
"""
