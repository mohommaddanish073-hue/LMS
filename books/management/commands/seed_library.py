"""Populate the library with categories and a starter catalogue.

Usage:
    python manage.py seed_library
    python manage.py seed_library --with-demo

The command is idempotent: existing categories, ISBNs and demo users are left
untouched.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from accounts.models import StudentProfile, create_student
from books.covers import save_generated_cover
from books.models import Book, Category
from circulation.models import BookIssue, BookRequest, Fine, Reservation
from circulation.services import refresh_overdues
from dashboard.models import LibrarySettings

CATEGORIES = [
    ("Computer Science", "Algorithms, systems, networks and the theory behind computing."),
    ("Programming", "Language guides, clean code practice and software craft."),
    ("Artificial Intelligence", "Machine learning, deep learning and intelligent systems."),
    ("Data Science", "Statistics, analysis and data-driven decision making."),
    ("Mathematics", "Discrete mathematics, algebra, calculus and logic."),
    ("Software Engineering", "Design, architecture and delivery of reliable software."),
    ("Mechanical Engineering", "Mechanics, dynamics and engineering design."),
    ("Physics", "Classical and modern physics for engineering students."),
    ("Chemistry", "Organic, inorganic and physical chemistry references."),
    ("Literature", "Novels, essays and narrative non-fiction."),
    ("General Knowledge", "Ideas, design, psychology and wider reading."),
]

BOOKS = [
    ("Clean Code", "Robert C. Martin", "9780132350884", "Programming", "Prentice Hall", 2008, "CS-A1-01", 4,
     "A handbook of agile software craftsmanship. Practical advice on naming, functions, testing and keeping code readable over time."),
    ("The Pragmatic Programmer", "Andrew Hunt", "9780201616224", "Programming", "Addison-Wesley", 1999, "CS-A1-02", 3,
     "Timeless advice on the craft of programming, from DRY principles to automating the boring parts of development."),
    ("Introduction to Algorithms", "Thomas H. Cormen", "9780262046305", "Computer Science", "MIT Press", 2022, "CS-A2-01", 3,
     "The comprehensive reference on algorithms, data structures and complexity analysis used in computer science courses."),
    ("Artificial Intelligence: A Modern Approach", "Stuart Russell", "9780134610993", "Artificial Intelligence", "Pearson", 2020, "AI-B1-01", 2,
     "A broad introduction to intelligent agents, search, reasoning, learning and the foundations of modern AI."),
    ("Deep Learning", "Ian Goodfellow", "9780262035613", "Artificial Intelligence", "MIT Press", 2016, "AI-B1-02", 2,
     "Mathematical foundations and modern techniques of deep neural networks, from optimisation to generative models."),
    ("Python Data Science Handbook", "Jake VanderPlas", "9781491912058", "Data Science", "O'Reilly Media", 2016, "DS-B2-01", 3,
     "Practical recipes with NumPy, pandas, Matplotlib and scikit-learn for everyday data analysis in Python."),
    ("Hands-On Machine Learning", "Aurelien Geron", "9781098125974", "Data Science", "O'Reilly Media", 2022, "DS-B2-02", 2,
     "A project-driven guide to building machine learning systems with scikit-learn, Keras and TensorFlow."),
    ("Discrete Mathematics and Its Applications", "Kenneth H. Rosen", "9780073383095", "Mathematics", "McGraw-Hill", 2018, "MA-C1-01", 4,
     "Logic, sets, combinatorics, graphs and number theory presented with clear examples and exercises."),
    ("Linear Algebra Done Right", "Sheldon Axler", "9783319110790", "Mathematics", "Springer", 2015, "MA-C1-02", 1,
     "A rigorous, proof-based treatment of vector spaces and linear operators without relying on determinants first."),
    ("Fundamentals of Physics", "David Halliday", "9781118230718", "Physics", "Wiley", 2013, "PH-D1-01", 3,
     "A standard first-year physics text covering mechanics, waves, thermodynamics and electromagnetism."),
    ("Organic Chemistry", "Paula Y. Bruice", "9780134042282", "Chemistry", "Pearson", 2016, "CH-D2-01", 2,
     "Structure, reactivity and reaction mechanisms with an emphasis on problem solving and visual models."),
    ("Concepts of Modern Physics", "Arthur Beiser", "9780070495531", "Physics", "McGraw-Hill", 2009, "PH-D1-02", 2,
     "Relativity, quantum mechanics, atomic structure and nuclear physics for undergraduate readers."),
    ("Engineering Mechanics: Dynamics", "J. L. Meriam", "9781118885840", "Mechanical Engineering", "Wiley", 2016, "ME-E1-01", 2,
     "Kinematics and kinetics of particles and rigid bodies with engineering applications and worked examples."),
    ("The Design of Everyday Things", "Don Norman", "9780465050659", "General Knowledge", "Basic Books", 2013, "GK-F1-01", 3,
     "Why some products feel effortless and others frustrating — a foundational book on human-centred design."),
    ("Sapiens: A Brief History of Humankind", "Yuval Noah Harari", "9780062316097", "Literature", "Harper", 2015, "LI-F2-01", 3,
     "A sweeping account of how Homo sapiens came to dominate the planet through language, myth and cooperation."),
    ("Head First Java", "Kathy Sierra", "9781491910771", "Programming", "O'Reilly Media", 2022, "CS-A1-03", 3,
     "A visual, example-heavy introduction to Java, objects and the conventions of modern application code."),
    ("Computer Networks", "Andrew S. Tanenbaum", "9780132126953", "Computer Science", "Pearson", 2011, "CS-A2-02", 2,
     "Layered network architecture, protocols, routing and the principles behind the internet."),
    ("Software Engineering", "Ian Sommerville", "9780133943030", "Software Engineering", "Pearson", 2015, "SE-A3-01", 3,
     "Process models, requirements, architecture, testing and project management for dependable software."),
    ("Database System Concepts", "Abraham Silberschatz", "9780078022159", "Computer Science", "McGraw-Hill", 2019, "CS-A2-03", 2,
     "Relational design, SQL, transactions, indexing and storage — the foundations of database systems."),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "9780374533557", "General Knowledge", "Farrar, Straus and Giroux", 2013, "GK-F1-02", 2,
     "A tour of the two systems that drive human judgement, with implications for decisions in every field."),
]

DEMO_STUDENTS = [
    {
        "username": "ananya.sharma",
        "email": "ananya.sharma@student.vitpune.ac.in",
        "full_name": "Ananya Sharma",
        "department": "Computer Science",
        "year_of_study": 2,
        "password": "Student@123",
    },
    {
        "username": "rohan.verma",
        "email": "rohan.verma@student.vitpune.ac.in",
        "full_name": "Rohan Verma",
        "department": "Data Science",
        "year_of_study": 3,
        "password": "Student@123",
    },
]


class Command(BaseCommand):
    help = "Seed catalogue categories and books (optionally demo circulation data)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-demo",
            action="store_true",
            help="Also create two demo students with loans, requests and a fine.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        created_categories = 0
        for name, description in CATEGORIES:
            _, created = Category.objects.get_or_create(
                name=name, defaults={"description": description}
            )
            created_categories += int(created)

        created_books = 0
        for title, author, isbn, category_name, publisher, year, shelf, qty, description in BOOKS:
            category = Category.objects.get(name=category_name)
            _, created = Book.objects.get_or_create(
                isbn=isbn,
                defaults={
                    "title": title,
                    "author": author,
                    "category": category,
                    "publisher": publisher,
                    "publication_year": year,
                    "shelf_number": shelf,
                    "total_quantity": qty,
                    "available_quantity": qty,
                    "description": description,
                },
            )
            created_books += int(created)

        self.stdout.write(
            f"Categories: {Category.objects.count()} total "
            f"({created_categories} new)."
        )
        self.stdout.write(
            f"Books: {Book.objects.count()} total ({created_books} new)."
        )

        library_name = LibrarySettings.load().library_name
        for book in Book.objects.filter(Q(cover="") | Q(cover__isnull=True)):
            save_generated_cover(book, library_name)

        if options["with_demo"]:
            self._create_demo_data()

        settings_obj = LibrarySettings.load()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete for {settings_obj.library_name}. "
                "Create staff access with: python manage.py createsuperuser"
            )
        )

    def _create_demo_data(self):
        if BookIssue.objects.exists():
            self.stdout.write("Demo circulation data already present — skipping.")
            return

        settings_obj = LibrarySettings.load()
        today = timezone.localdate()
        students = []
        for data in DEMO_STUDENTS:
            password = data.pop("password")
            user = StudentProfile.objects.filter(
                user__username=data["username"]
            ).first()
            if user is None:
                student, _profile = create_student(password=password, **data)
            else:
                student = user.user
            students.append(student)

        ananya, rohan = students

        def loan(book_isbn, student, issued_days_ago, loan_days, returned_days_ago=None):
            book = Book.objects.get(isbn=book_isbn)
            issue_date = today - timedelta(days=issued_days_ago)
            due_date = issue_date + timedelta(days=loan_days)
            return_date = (
                today - timedelta(days=returned_days_ago)
                if returned_days_ago is not None
                else None
            )
            issue = BookIssue.objects.create(
                book=book,
                student=student,
                issue_date=issue_date,
                due_date=due_date,
                return_date=return_date,
                status=(
                    BookIssue.Status.RETURNED
                    if return_date
                    else BookIssue.Status.ISSUED
                ),
            )
            if return_date is None:
                Book.objects.filter(pk=book.pk).update(
                    available_quantity=F("available_quantity") - 1
                )
            if return_date and return_date > due_date:
                days = (return_date - due_date).days
                Fine.objects.create(
                    issue=issue,
                    student=student,
                    amount=settings_obj.fine_per_day * days,
                    days_overdue=days,
                )
            return issue

        loan("9780132350884", ananya, 6, 14)            # on time
        loan("9780062316097", ananya, 18, 14)           # overdue
        loan("9780262035613", rohan, 3, 14)             # on time
        loan("9783319110790", rohan, 30, 14)            # single copy, now unavailable
        loan("9780201616224", rohan, 26, 14, returned_days_ago=9)  # returned late

        BookRequest.objects.create(
            student=ananya,
            book=Book.objects.get(isbn="9780262046305"),
            note="Needed for the algorithms assignment.",
        )
        BookRequest.objects.create(
            student=rohan,
            book=Book.objects.get(isbn="9780374533557"),
        )
        Reservation.objects.create(
            book=Book.objects.get(isbn="9783319110790"), student=ananya
        )

        refresh_overdues()
        self.stdout.write(
            self.style.SUCCESS(
                "Demo students created: ananya.sharma and rohan.verma "
                "(password Student@123)."
            )
        )
