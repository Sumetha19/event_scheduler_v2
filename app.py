from flask import Flask, render_template, request, redirect, url_for, flash ,make_response
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from dateutil import parser

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///events.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'dev-secret'

db = SQLAlchemy(app)

# --- Models ---
class Resource(db.Model):
    __tablename__ = 'resources'
    resource_id = db.Column(db.Integer, primary_key=True)
    resource_name = db.Column(db.String(120), nullable=False)
    resource_type = db.Column(db.String(80), nullable=True)
    allocations = db.relationship('EventResourceAllocation', back_populates='resource', cascade='all, delete-orphan')

class Event(db.Model):
    __tablename__ = 'events'
    event_id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    description = db.Column(db.Text, nullable=True)
    allocations = db.relationship('EventResourceAllocation', back_populates='event', cascade='all, delete-orphan')

class EventResourceAllocation(db.Model):
    __tablename__ = 'event_resource_allocations'
    allocation_id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey('events.event_id'), nullable=False)
    resource_id = db.Column(db.Integer, db.ForeignKey('resources.resource_id'), nullable=False)
    event = db.relationship('Event', back_populates='allocations')
    resource = db.relationship('Resource', back_populates='allocations')

# --- Helpers ---
def intervals_overlap(a_start, a_end, b_start, b_end):
    return a_start < b_end and b_start < a_end

def resource_has_conflict(resource_id, new_start, new_end, exclude_event_id=None):
    query = Event.query.join(EventResourceAllocation).filter(EventResourceAllocation.resource_id == resource_id)
    if exclude_event_id:
        query = query.filter(Event.event_id != exclude_event_id)
    conflicts = []
    for ev in query.all():
        if intervals_overlap(new_start, new_end, ev.start_time, ev.end_time):
            conflicts.append(ev)
    return conflicts
def compute_conflicting_event_ids():
    """
    Returns a set of event_id values for events that have at least one time-overlap
    with another event on the same resource.
    """
    conflicting = set()
    # for each resource, check its events pairwise (sorted by start_time)
    for r in Resource.query.all():
        evs = [alloc.event for alloc in r.allocations]
        evs_sorted = sorted(evs, key=lambda x: x.start_time)
        for i in range(len(evs_sorted)):
            for j in range(i + 1, len(evs_sorted)):
                a = evs_sorted[i]
                b = evs_sorted[j]
                if intervals_overlap(a.start_time, a.end_time, b.start_time, b.end_time):
                    conflicting.add(a.event_id)
                    conflicting.add(b.event_id)
    return conflicting


# --- Routes ---
@app.route('/')
def index():
    # counts
    resources_count = Resource.query.count()
    events_count = Event.query.count()

    # compute number of resources that currently have at least one conflict
    conflicts_resources = 0
    for r in Resource.query.all():
        evs = [alloc.event for alloc in r.allocations]
        evs_sorted = sorted(evs, key=lambda x: x.start_time)
        found = False
        for i in range(len(evs_sorted)):
            for j in range(i + 1, len(evs_sorted)):
                if intervals_overlap(evs_sorted[i].start_time, evs_sorted[i].end_time,
                                     evs_sorted[j].start_time, evs_sorted[j].end_time):
                    found = True
                    break
            if found:
                break
        if found:
            conflicts_resources += 1

    # upcoming events (next 6)
    now = datetime.now()
    upcoming_events = Event.query.filter(Event.start_time >= now).order_by(Event.start_time).limit(6).all()

    return render_template('index.html',
                           resources_count=resources_count,
                           events_count=events_count,
                           conflicts_count=conflicts_resources,
                           upcoming_events=upcoming_events)



# List pages
@app.route('/resources')
def list_resources():
    resources = Resource.query.all()
    return render_template('resources_list.html', resources=resources)

@app.route('/events')
def list_events():
    events = Event.query.order_by(Event.start_time).all()
    conflict_event_ids = compute_conflicting_event_ids()
    return render_template('events_list.html', events=events, conflict_event_ids=conflict_event_ids)


# Create resource
@app.route('/resources/create', methods=['GET','POST'])
def create_resource():
    if request.method == 'POST':
        name = request.form.get('resource_name')
        rtype = request.form.get('resource_type')
        if not name:
            flash("Please provide resource name", "danger")
            return redirect(url_for('create_resource'))
        r = Resource(resource_name=name, resource_type=rtype)
        db.session.add(r)
        db.session.commit()
        flash("Resource created", "success")
        return redirect(url_for('list_resources'))
    return render_template('resources_create.html')

# Create event with conflict detection
@app.route('/events/create', methods=['GET','POST'])
def create_event():
    resources = Resource.query.all()
    if request.method == 'POST':
        title = request.form.get('title')
        start_str = request.form.get('start_time')
        end_str = request.form.get('end_time')
        description = request.form.get('description')
        resource_ids = request.form.getlist('resources')

        # parse datetimes
        try:
            start = parser.parse(start_str)
            end = parser.parse(end_str)
        except Exception:
            flash("Invalid date/time format. Use the fields provided.", "danger")
            return render_template('events_create.html', resources=resources, form=request.form)

        if start >= end:
            flash("Start time must be before end time", "danger")
            return render_template('events_create.html', resources=resources, form=request.form)

        # check conflicts for each selected resource
        conflict_details = []
        for rid in resource_ids:
            conflicts = resource_has_conflict(int(rid), start, end)
            if conflicts:
                res = Resource.query.get(int(rid))
                conflict_details.append({'resource': res, 'conflicts': conflicts})

        if conflict_details:
            flash("Conflict detected for selected resource(s). See details below.", "danger")
            return render_template('events_create.html', resources=resources, form=request.form, conflicts=conflict_details)

        # create event
        ev = Event(title=title, start_time=start, end_time=end, description=description)
        db.session.add(ev)
        db.session.flush()  # to get ev.event_id

        for rid in resource_ids:
            alloc = EventResourceAllocation(event_id=ev.event_id, resource_id=int(rid))
            db.session.add(alloc)
        db.session.commit()
        flash("Event created", "success")
        return redirect(url_for('list_events'))

    return render_template('events_create.html', resources=resources)

# Utilisation report
@app.route('/reports/utilisation', methods=['GET','POST'])
def utilisation_report():
    resources = Resource.query.all()
    report = []
    started = False
    range_start = None
    range_end = None
    if request.method == 'POST':
        # parse range
        try:
            range_start = parser.parse(request.form.get('range_start'))
            range_end = parser.parse(request.form.get('range_end'))
        except Exception:
            flash("Invalid date/time format for range. Use the placeholders.", "danger")
            return render_template('reports_utilisation.html', report=report, resources=resources, started=False)

        if range_start >= range_end:
            flash("Range start must be before range end", "danger")
            return render_template('reports_utilisation.html', report=report, resources=resources, started=False)

        # compute hours used per resource and upcoming bookings
        for r in resources:
            total_hours = 0.0
            upcoming = []
            for alloc in r.allocations:
                ev = alloc.event
                # if event overlaps the requested range
                if intervals_overlap(range_start, range_end, ev.start_time, ev.end_time):
                    ov_start = max(range_start, ev.start_time)
                    ov_end = min(range_end, ev.end_time)
                    delta_hours = (ov_end - ov_start).total_seconds() / 3600.0
                    total_hours += delta_hours
                # upcoming bookings (start in future)
                if ev.start_time >= datetime.now():
                    upcoming.append(ev)
            report.append({'resource': r, 'hours': round(total_hours, 2), 'upcoming': upcoming})
        started = True

    return render_template('reports_utilisation.html', report=report, resources=resources, started=started, range_start=range_start, range_end=range_end)

def export_utilisation_csv():
    start = request.form.get('start')
    end = request.form.get('end')

    start_dt = parser.parse(start)
    end_dt = parser.parse(end)

    resources = Resource.query.all()

    # Create an in-memory CSV
    output = []
    output.append(["Resource", "Type", "Total Hours Used"])

    for r in resources:
        total = 0
        for alloc in r.allocations:
            if alloc.event.end_time <= start_dt or alloc.event.start_time >= end_dt:
                continue  # ignore events outside requested window

            overlap_start = max(alloc.event.start_time, start_dt)
            overlap_end = min(alloc.event.end_time, end_dt)
            hours = (overlap_end - overlap_start).total_seconds() / 3600
            if hours > 0:
                total += hours

        output.append([r.resource_name, r.resource_type or "", round(total, 2)])

    # Convert to CSV text
    si = []
    for row in output:
        si.append(",".join(map(str, row)))
    csv_content = "\n".join(si)

    # HTTP response
    response = make_response(csv_content)
    response.headers["Content-Disposition"] = "attachment; filename=utilisation_report.csv"
    response.headers["Content-Type"] = "text/csv"

    return response

# Seed demo data route (safe to re-run)
@app.route('/seed-demo')
def seed_demo():
    db.drop_all()
    db.create_all()
    r1 = Resource(resource_name="Room A", resource_type="room")
    r2 = Resource(resource_name="Instructor Alice", resource_type="instructor")
    r3 = Resource(resource_name="Projector 1", resource_type="equipment")
    db.session.add_all([r1, r2, r3])
    db.session.commit()

    ev1 = Event(title="Python Workshop", start_time=datetime(2025,12,15,9,0), end_time=datetime(2025,12,15,12,0), description="Intro")
    ev2 = Event(title="Data Analysis Class", start_time=datetime(2025,12,15,11,0), end_time=datetime(2025,12,15,13,0), description="Pandas")
    ev3 = Event(title="ML Seminar", start_time=datetime(2025,12,15,12,0), end_time=datetime(2025,12,15,15,0), description="Intro to ML")
    db.session.add_all([ev1, ev2, ev3])
    db.session.commit()

    db.session.add_all([
        EventResourceAllocation(event_id=ev1.event_id, resource_id=r1.resource_id),
        EventResourceAllocation(event_id=ev2.event_id, resource_id=r1.resource_id),
        EventResourceAllocation(event_id=ev3.event_id, resource_id=r3.resource_id),
    ])
    db.session.commit()
    return "Seeded demo data (3 resources, 3 events). Visit /events and /resources to see them."

@app.route('/resources/edit/<int:resource_id>', methods=['GET', 'POST'])
def edit_resource(resource_id):
    resource = Resource.query.get_or_404(resource_id)

    if request.method == 'POST':
        resource.resource_name = request.form['resource_name']
        resource.resource_type = request.form['resource_type']
        db.session.commit()
        return redirect('/resources')

    return render_template('resources_edit.html', resource=resource)

@app.route('/resources/delete/<int:resource_id>', methods=['POST'])
def delete_resource(resource_id):
    resource = Resource.query.get_or_404(resource_id)

    # delete allocations first (FK constraint)
    for alloc in resource.allocations:
        db.session.delete(alloc)

    db.session.delete(resource)
    db.session.commit()
    return redirect('/resources')

@app.route('/events/edit/<int:event_id>', methods=['GET', 'POST'])
def edit_event(event_id):
    event = Event.query.get_or_404(event_id)

    if request.method == 'POST':
        # basic fields
        event.title = request.form.get('title', event.title)
        event.description = request.form.get('description', event.description)

        # parse datetime-local inputs; we imported `parser` earlier: from dateutil import parser
        start_raw = request.form.get('start_time')
        end_raw = request.form.get('end_time')
        try:
            if start_raw:
                event.start_time = parser.parse(start_raw)
            if end_raw:
                event.end_time = parser.parse(end_raw)
        except Exception as e:
            # if parsing fails, flash and return the edit page (optional)
            # flash("Invalid date/time format", "danger")
            return render_template('events_edit.html', event=event, resources=Resource.query.all())

        # new resource allocations (remove old, add new)
        resource_ids = request.form.getlist('resources')

        # remove old allocations
        for alloc in list(event.allocations):
            db.session.delete(alloc)
        db.session.flush()

        # add new allocations using correct model name EventResourceAllocation
        for rid in resource_ids:
            alloc = EventResourceAllocation(event_id=event.event_id, resource_id=int(rid))
            db.session.add(alloc)

        db.session.commit()
        return redirect(url_for('list_events'))

    # GET -> show form
    resources = Resource.query.all()
    return render_template('events_edit.html', event=event, resources=resources)


@app.route('/events/delete/<int:event_id>', methods=['POST'])
def delete_event(event_id):
    event = Event.query.get_or_404(event_id)

    # delete allocations first
    for alloc in event.allocations:
        db.session.delete(alloc)

    db.session.delete(event)
    db.session.commit()
    return redirect('/events')


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
