from flask import Blueprint, render_template, request, redirect, url_for, jsonify
from .models import Expense
from . import db
from .models import Category

bp = Blueprint('main', __name__)


@bp.route('/')
def index():
    expenses = Expense.query.order_by(Expense.id.desc()).all()
    total = sum(e.amount for e in expenses)

    # compute totals by category for the chart
    cat_totals = {}
    for e in expenses:
        key = e.category or 'Uncategorized'
        cat_totals[key] = cat_totals.get(key, 0) + e.amount

    categories = list(cat_totals.keys())
    amounts = [cat_totals[c] for c in categories]

    # compute totals by month and by day within each month
    from datetime import datetime
    import calendar

    # initialize all months to zero so chart shows all 12 months
    month_totals = {calendar.month_name[i]: 0.0 for i in range(1, 13)}
    day_totals = {calendar.month_name[i]: {} for i in range(1, 13)}

    for e in expenses:
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            # skip invalid dates
            continue
        month_name = calendar.month_name[dt.month]
        month_totals[month_name] = month_totals.get(month_name, 0) + e.amount
        day_map = day_totals.setdefault(month_name, {})
        day_map[dt.day] = day_map.get(dt.day, 0) + e.amount

    # calendar order for months (Jan..Dec)
    months_ordered = [calendar.month_name[i] for i in range(1, 13)]

    # months that actually have entries (for the monthly summary section)
    months_with_entries = [m for m in months_ordered if month_totals.get(m, 0) > 0]

    return render_template('index.html', expenses=expenses, total=total,
                           categories=categories, amounts=amounts,
                           month_totals=month_totals, day_totals=day_totals,
                           months_ordered=months_ordered, months_with_entries=months_with_entries)


@bp.route('/add', methods=('GET', 'POST'))
def add():
    if request.method == 'POST':
        description = request.form.get('description', '').strip()
        amount = float(request.form.get('amount') or 0)
        date = request.form.get('date', '')
        category = request.form.get('category', 'Uncategorized').strip() or 'Uncategorized'
        e = Expense(description=description, amount=amount, date=date, category=category)
        db.session.add(e)
        db.session.commit()
        return redirect(url_for('main.index'))
    return render_template('form.html', action='Add', expense=None)


@bp.route('/edit/<int:id>', methods=('GET', 'POST'))
def edit(id):
    expense = Expense.query.get_or_404(id)
    if request.method == 'POST':
        expense.description = request.form.get('description', '').strip()
        expense.amount = float(request.form.get('amount') or 0)
        expense.date = request.form.get('date', '')
        expense.category = request.form.get('category', 'Uncategorized').strip() or 'Uncategorized'
        db.session.commit()
        return redirect(url_for('main.index'))
    return render_template('form.html', action='Edit', expense=expense)


@bp.route('/delete/<int:id>', methods=('POST',))
def delete(id):
    expense = Expense.query.get_or_404(id)
    db.session.delete(expense)
    db.session.commit()
    return redirect(url_for('main.index'))


@bp.route('/admin/categories', methods=('GET', 'POST'))
def manage_categories():
    if request.method == 'POST':
        name = (request.form.get('name') or '').strip()
        if name:
            # avoid duplicates
            if not Category.query.filter_by(name=name).first():
                db.session.add(Category(name=name))
                db.session.commit()
        return redirect(url_for('main.manage_categories'))
    categories = Category.query.order_by(Category.id).all()
    return render_template('admin_categories.html', categories=categories)


@bp.route('/admin/categories/delete/<int:id>', methods=('POST',))
def delete_category(id):
    c = Category.query.get_or_404(id)
    # protect against deleting categories that are in use: reassign to 'Uncategorized' if exists
    unc = Category.query.filter_by(name='Uncategorized').first()
    if not unc:
        unc = Category(name='Uncategorized')
        db.session.add(unc)
        db.session.commit()

    from sqlalchemy import update
    db.session.execute(update(Expense).where(Expense.category == c.name).values(category=unc.name))
    db.session.delete(c)
    db.session.commit()
    return redirect(url_for('main.manage_categories'))


@bp.route('/api/chart_data')
def api_chart_data():
    """Return monthly and category totals in rupees."""
    expenses = Expense.query.order_by(Expense.date).all()
    month_totals = {}
    category_totals = {}
    months_order = []
    for e in expenses:
        try:
            from datetime import datetime
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            continue
        m = dt.strftime('%b %Y')
        month_totals.setdefault(m, 0.0)
        month_totals[m] += float(e.amount)
        if m not in months_order:
            months_order.append(m)
        cat = e.category or 'Uncategorized'
        category_totals.setdefault(cat, 0.0)
        category_totals[cat] += float(e.amount)

    months = months_order
    month_values = [round(month_totals.get(m, 0.0), 2) for m in months]
    cats = list(category_totals.keys())
    cat_values = [round(category_totals[c], 2) for c in cats]

    return jsonify({
        'currency': 'INR',
        'months': months,
        'month_values': month_values,
        'categories': cats,
        'category_values': cat_values,
    })


@bp.route('/charts')
def charts():
    return render_template('charts.html')


@bp.route('/month/<month_name>')
def month_view(month_name):
    """Show detailed expenses for a given month (month_name like 'January')."""
    from datetime import datetime
    import calendar

    # get all expenses and filter by month name
    expenses = Expense.query.order_by(Expense.date.desc()).all()
    filtered = []
    for e in expenses:
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            continue
        if calendar.month_name[dt.month].lower() == month_name.lower():
            filtered.append((dt, e))

    # sort by day
    filtered.sort(key=lambda x: x[0].day)
    # unwrap
    expenses_sorted = [e for dt, e in filtered]
    # totals by day
    day_map = {}
    for dt, e in filtered:
        day_map[dt.day] = day_map.get(dt.day, 0) + e.amount

    total = sum(e.amount for e in expenses_sorted)
    return render_template('month_detail.html', month=month_name, expenses=expenses_sorted, total=total, day_map=day_map)


@bp.route('/export/monthly_summary.csv')
def export_monthly_summary():
    """Export monthly totals as CSV."""
    from io import StringIO
    import csv
    from datetime import datetime
    import calendar

    expenses = Expense.query.order_by(Expense.date).all()
    cur = 'INR'
    rate = 1.0
    month_totals = {}
    for e in expenses:
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            continue
        m = calendar.month_name[dt.month]
        month_totals[m] = month_totals.get(m, 0) + (e.amount * rate)

    si = StringIO()
    writer = csv.writer(si)
    writer.writerow(['Month', f'Total ({cur})'])
    for m, amt in month_totals.items():
        writer.writerow([m, f"{amt:.2f}"])

    output = si.getvalue()
    from flask import Response
    return Response(output, mimetype='text/csv', headers={"Content-Disposition": f"attachment; filename=monthly_summary_{cur}.csv"})


@bp.route('/export/month/<month_name>.csv')
def export_month(month_name):
    """Export detailed expenses for a given month as CSV."""
    from io import StringIO
    import csv
    from datetime import datetime
    import calendar

    expenses = Expense.query.order_by(Expense.date).all()
    rows = []
    cur = 'INR'
    rate = 1.0
    for e in expenses:
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            continue
        if calendar.month_name[dt.month].lower() == month_name.lower():
            rows.append((dt, e))

    si = StringIO()
    writer = csv.writer(si)
    writer.writerow(['Date', 'Description', 'Category', f'Amount ({cur})'])
    for dt, e in rows:
        amt_conv = e.amount * rate
        writer.writerow([dt.strftime('%Y-%m-%d'), e.description, e.category, f"{amt_conv:.2f}"])

    output = si.getvalue()
    from flask import Response
    filename = f"expenses_{month_name.lower()}_{cur}.csv"
    return Response(output, mimetype='text/csv', headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.route('/heatmap')
def heatmap():
    """Render a month-vs-day heatmap for expenses."""
    from datetime import datetime
    import calendar

    expenses = Expense.query.order_by(Expense.date).all()
    heat = {}  # month_name -> {day -> total} in INR
    max_amt = 0.0
    for e in expenses:
        try:
            dt = datetime.strptime(e.date, '%Y-%m-%d')
        except Exception:
            continue
        m = calendar.month_name[dt.month]
        day_map = heat.setdefault(m, {})
        day_map[dt.day] = day_map.get(dt.day, 0) + e.amount
        if day_map[dt.day] > max_amt:
            max_amt = day_map[dt.day]

    # order months calendar-wise
    months_ordered = [calendar.month_name[i] for i in range(1,13) if calendar.month_name[i] in heat]
    return render_template('heatmap.html', heat=heat, months=months_ordered, max_amt=max_amt)
