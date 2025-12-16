Event Scheduler (Flask)

This is a simple Flask web application for managing events and shared resources such as rooms and equipment.
It allows users to create events, assign resources, prevent double bookings, and view basic usage reports.

Features

Add and view Resources

Add and view Events

Assign resources to events

Automatic conflict detection to avoid overlapping bookings

Utilisation report showing resource usage within a date range

How to Run

Open PowerShell and go to the project folder:

cd E:\event_scheduler


Activate the virtual environment:

.\venv\Scripts\Activate.ps1


Install dependencies:

pip install -r requirements.txt


Start the application:

python app.py


Open in browser:

http://127.0.0.1:5000/

Screensshots:

![alt text](assets/dashboard.png)
![alt text](assets/events.png)
![alt text](assets/resources.png)
![alt text](<assets/utilisation report.png>)


## Demo Video

🎥 Demo video of the application is available here:

[Click to view demo video](assets/Vedio.mp4)