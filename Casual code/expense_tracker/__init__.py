from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask import session, request

db = SQLAlchemy()


def create_app():
    app = Flask(__name__, static_folder='static', template_folder='templates')
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expenses.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    # development secret for session support (override in production)
    app.config.setdefault('SECRET_KEY', 'dev-secret')
    db.init_app(app)

    # inject categories from DB into templates (fall back to config)
    from . import config
    from .models import Category

    @app.context_processor
    def inject_config():
        try:
            cats = [c.name for c in Category.query.order_by(Category.id).all()]
            if cats:
                return {'CATEGORIES': cats}
        except Exception:
            pass
        return {'CATEGORIES': config.CATEGORIES}

    with app.app_context():
        from . import routes  # registers blueprint
        # create any new tables (Category, etc.)
        db.create_all()

        # Ensure `category` column exists on existing `expense` table. Older DBs
        # may not have this column; add it if missing and populate defaults.
        from sqlalchemy import text
        try:
            res = db.session.execute(text("PRAGMA table_info(expense);"))
            cols = [r[1] for r in res.fetchall()]
            if 'category' not in cols:
                # add nullable column, then set default values on existing rows
                db.session.execute(text("ALTER TABLE expense ADD COLUMN category VARCHAR(50);"))
                db.session.execute(text("UPDATE expense SET category = :val WHERE category IS NULL OR category = '' ;"), {'val': 'Uncategorized'})
                db.session.commit()
        except Exception:
            # if anything goes wrong, continue — app will still start and user can migrate manually
            db.session.rollback()

        # ensure default categories exist in categories table
        if Category.query.count() == 0:
            for name in config.CATEGORIES:
                db.session.add(Category(name=name))
            db.session.commit()

        app.register_blueprint(routes.bp)

    # expose currency settings and a formatting filter to templates
    @app.template_filter('format_currency')
    def format_currency(value):
        try:
            amt = float(value)
        except Exception:
            return value
        # use thousands separator
        return f"{config.CURRENCY_SYMBOL}{amt:,.2f}"

    # make currency symbol available in templates
    app.jinja_env.globals['CURRENCY_SYMBOL'] = config.CURRENCY_SYMBOL

    @app.template_filter('display_amount')
    def display_amount(value):
        try:
            amt = float(value)
        except Exception:
            return value
        return f"{config.CURRENCY_SYMBOL}{amt:,.2f}"

    return app
