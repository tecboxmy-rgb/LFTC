from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker
import datetime

# Создаём файл реальной базы данных SQLite в папке проекта
SQLALCHEMY_DATABASE_URL = "sqlite:///./carpool.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- ТАБЛИЦЫ БАЗЫ ДАННЫХ (по ER-диаграмме) ---

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True)
    phone = Column(String, unique=True, nullable=False)
    reg_date = Column(DateTime, default=datetime.datetime.utcnow)
    is_verified = Column(Boolean, default=True)
    rating = Column(Float, default=5.0)
    bonus_points = Column(Integer, default=0)
    badges = Column(String, default="")  # Храним значки через запятую

class Vehicle(Base):
    __tablename__ = "vehicles"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    brand = Column(String, nullable=False)
    model = Column(String, nullable=False)
    year = Column(Integer)
    color = Column(String)
    plate_number = Column(String, unique=True, nullable=False)
    is_verified = Column(Boolean, default=True)

class Trip(Base):
    __tablename__ = "trips"

    id = Column(Integer, primary_key=True, index=True)
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id"), nullable=False)
    departure_point = Column(String, nullable=False)
    destination_point = Column(String, nullable=False)
    stops = Column(String, default="")
    pickup_point = Column(String, default="")   # Точное место посадки
    dropoff_point = Column(String, default="")  # Точное место высадки
    departure_time = Column(String, nullable=False)
    total_seats = Column(Integer, nullable=False)
    free_seats = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)
    recommended_price = Column(Float, nullable=False)
    status = Column(String, default="active")  # active, completed, canceled

class Booking(Base):
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False)
    passenger_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    seats_count = Column(Integer, default=1)
    status = Column(String, default="pending")  # pending, confirmed, rejected, completed
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    trip_id = Column(Integer, ForeignKey("trips.id"), nullable=False)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(String)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
