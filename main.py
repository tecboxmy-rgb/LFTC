from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import text
import models
import hashlib
from models import engine, SessionLocal, User, Vehicle, Trip, Booking, Review

models.Base.metadata.create_all(bind=engine)


def hash_password(password: str) -> str:
    return hashlib.sha256(password.strip().encode("utf-8")).hexdigest()


def ensure_columns():
    """Безопасно добавляет новые колонки в существующую БД на Render без потери данных."""
    with engine.begin() as conn:
        for col in ["pickup_point", "dropoff_point"]:
            try:
                conn.execute(text(f"ALTER TABLE trips ADD COLUMN {col} VARCHAR DEFAULT ''"))
            except Exception:
                pass
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR DEFAULT ''"))
        except Exception:
            pass
        # Устанавливаем пароль '1234' всем существующим пользователям, у которых он ещё не задан
        default_hash = hash_password("1234")
        conn.execute(text(f"UPDATE users SET password_hash = '{default_hash}' WHERE password_hash IS NULL OR password_hash = ''"))



ensure_columns()

app = FastAPI(title="Поиск попутчика API + SQLite (Версия 1.05)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    db = SessionLocal()
    if db.query(User).count() == 0:
        driver = User(
            id=1,
            full_name="Когунь Александр",
            email="alex@mrtk.by",
            phone="+375291112233",
            is_verified=True,
            rating=5.0,
            bonus_points=100,
            badges="Топ-водитель,Пунктуальный"
        )
        passenger = User(
            id=2,
            full_name="Иванов Иван (Пассажир)",
            email="ivan@mrtk.by",
            phone="+375294445566",
            is_verified=True,
            rating=5.0,
            bonus_points=40,
            badges="Пунктуальный пассажир"
        )
        car = Vehicle(
            id=1,
            owner_id=1,
            brand="Lada",
            model="Largus Cross",
            year=2019,
            color="Серый",
            plate_number="1234 AB-7",
            is_verified=True
        )
        db.add_all([driver, passenger, car])
        db.commit()
        default_hash = hash_password("1234")
        db.execute(text("UPDATE users SET password_hash = :h"), {"h": default_hash})
        db.commit()
    db.close()



init_db()


class VehicleCreate(BaseModel):
    owner_id: int
    brand: str
    model: str
    year: int
    color: str
    plate_number: str


class TripCreate(BaseModel):
    driver_id: int
    vehicle_id: int
    departure_point: str
    destination_point: str
    stops: Optional[str] = ""
    pickup_point: Optional[str] = ""
    dropoff_point: Optional[str] = ""
    departure_time: str
    total_seats: int
    price: float


class BookingCreate(BaseModel):
    trip_id: int
    passenger_id: int
    seats_count: int = 1


class ReviewCreate(BaseModel):
    trip_id: int
    reviewer_id: int
    target_id: int
    rating: int
    comment: str = ""


class UserRegister(BaseModel):
    full_name: str
    email: str
    phone: str
    password: str
    role: str  # "driver" или "passenger"


class UserLogin(BaseModel):
    phone: str
    password: str


@app.post("/api/v1/auth/register", summary="Регистрация нового пользователя")
def register_user(data: UserRegister, db: Session = Depends(get_db)):
    if len(data.password.strip()) < 4:
        raise HTTPException(status_code=400, detail="Пароль должен содержать минимум 4 символа")

    existing = db.query(User).filter(User.phone == data.phone).first()
    if existing:
        raise HTTPException(status_code=400, detail="Пользователь с таким телефоном уже существует")

    role_tag = f"role:{data.role}"
    default_badge = "Новичок"
    new_user = User(
        full_name=data.full_name,
        email=data.email,
        phone=data.phone,
        is_verified=True,
        rating=5.0,
        bonus_points=20,
        badges=f"{role_tag},{default_badge}"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    # Сохраняем хэш пароля в БД
    db.execute(
        text("UPDATE users SET password_hash = :h WHERE id = :uid"),
        {"h": hash_password(data.password), "uid": new_user.id}
    )
    db.commit()

    return {
        "status": "success",
        "user_id": new_user.id,
        "full_name": new_user.full_name,
        "role": data.role
    }


@app.post("/api/v1/auth/login", summary="Авторизация по номеру телефона и паролю")
def login_user(data: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.phone == data.phone).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден. Зарегистрируйтесь.")

    # Проверяем пароль
    stored_hash = db.execute(
        text("SELECT password_hash FROM users WHERE id = :uid"),
        {"uid": user.id}
    ).scalar()

    if not stored_hash or stored_hash != hash_password(data.password):
        raise HTTPException(status_code=401, detail="Неверный пароль! Доступ запрещён.")

    role = "passenger"
    if "role:driver" in user.badges or user.id == 1:
        role = "driver"

    return {
        "status": "success",
        "user_id": user.id,
        "full_name": user.full_name,
        "role": role
    }

@app.get("/api/v1/users/{user_id}", summary="Получить профиль пользователя из БД")
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")

    vehicles = db.query(Vehicle).filter(Vehicle.owner_id == user_id).all()
    badges_list = [b for b in user.badges.split(",") if b and not b.startswith("role:")]

    # Загружаем отзывы о пользователе
    user_reviews = db.query(Review).filter(Review.target_id == user_id).all()
    reviews_data = []
    for rev in user_reviews:
        reviewer = db.query(User).filter(User.id == rev.reviewer_id).first()
        reviews_data.append({
            "reviewer_name": reviewer.full_name if reviewer else "Пользователь",
            "rating": rev.rating,
            "comment": rev.comment
        })

    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "is_verified": user.is_verified,
        "rating": user.rating,
        "bonus_points": user.bonus_points,
        "badges": badges_list,
        "reviews": reviews_data,
        "vehicles": [
            {
                "id": v.id,
                "brand": v.brand,
                "model": v.model,
                "plate_number": v.plate_number,
                "is_verified": v.is_verified
            } for v in vehicles
        ]
    }


@app.post("/api/v1/vehicles/create", summary="Зарегистрировать ТС в БД")
def add_vehicle(vehicle: VehicleCreate, db: Session = Depends(get_db)):
    existing = db.query(Vehicle).filter(Vehicle.plate_number == vehicle.plate_number).first()
    if existing:
        raise HTTPException(status_code=400, detail="Автомобиль с таким номером уже зарегистрирован")

    new_v = Vehicle(**vehicle.dict(), is_verified=True)
    db.add(new_v)
    db.commit()
    db.refresh(new_v)
    return {"status": "success", "vehicle_id": new_v.id}


@app.post("/api/v1/trips/create", summary="Опубликовать поездку в БД")
def create_trip(trip: TripCreate, db: Session = Depends(get_db)):
    if trip.total_seats <= 0 or trip.price < 0:
        raise HTTPException(status_code=400, detail="Некорректное число мест или цена")

    new_trip = Trip(
        driver_id=trip.driver_id,
        vehicle_id=trip.vehicle_id,
        departure_point=trip.departure_point,
        destination_point=trip.destination_point,
        stops=trip.stops or "",
        pickup_point=trip.pickup_point or "",
        dropoff_point=trip.dropoff_point or "",
        departure_time=trip.departure_time,
        total_seats=trip.total_seats,
        free_seats=trip.total_seats,
        price=trip.price,
        recommended_price=15.0,
        status="active"
    )
    db.add(new_trip)
    db.commit()
    db.refresh(new_trip)
    return {"status": "success", "trip_id": new_trip.id}


@app.get("/api/v1/trips/search", summary="Поиск поездок в БД")
def search_trips(
    departure_point: Optional[str] = Query(None),
    destination_point: Optional[str] = Query(None),
    max_price: Optional[float] = Query(None),
    db: Session = Depends(get_db)
):
    query = db.query(Trip).filter(Trip.status == "active", Trip.free_seats > 0)

    if departure_point:
        query = query.filter(Trip.departure_point.ilike(f"%{departure_point.strip()}%"))
    if destination_point:
        query = query.filter(Trip.destination_point.ilike(f"%{destination_point.strip()}%"))
    if max_price is not None:
        query = query.filter(Trip.price <= max_price)

    trips = query.all()
    results = []
    for t in trips:
        driver = db.query(User).filter(User.id == t.driver_id).first()
        results.append({
            "id": t.id,
            "driver_id": t.driver_id,
            "driver_name": driver.full_name if driver else "Водитель",
            "driver_rating": driver.rating if driver else 5.0,
            "departure_point": t.departure_point,
            "destination_point": t.destination_point,
            "stops": t.stops,
            "pickup_point": t.pickup_point or "",
            "dropoff_point": t.dropoff_point or "",
            "departure_time": t.departure_time,
            "total_seats": t.total_seats,
            "free_seats": t.free_seats,
            "price": t.price,
            "status": t.status
        })
    return results


@app.get("/api/v1/trips/all", summary="Все поездки из БД")
def get_all_trips(driver_id: Optional[int] = Query(None), db: Session = Depends(get_db)):
    query = db.query(Trip)
    if driver_id is not None:
        query = query.filter(Trip.driver_id == driver_id)
    trips = query.all()
    return [
        {
            "id": t.id,
            "driver_id": t.driver_id,
            "departure_point": t.departure_point,
            "destination_point": t.destination_point,
            "pickup_point": t.pickup_point or "",
            "dropoff_point": t.dropoff_point or "",
            "departure_time": t.departure_time,
            "free_seats": t.free_seats,
            "total_seats": t.total_seats,
            "price": t.price,
            "status": t.status
        } for t in trips
    ]


@app.post("/api/v1/bookings/create", summary="Создать заявку в БД")
def create_booking(booking: BookingCreate, db: Session = Depends(get_db)):
    trip = db.query(Trip).filter(Trip.id == booking.trip_id, Trip.status == "active").first()
    if not trip:
        raise HTTPException(status_code=404, detail="Активная поездка не найдена")
    if trip.free_seats < booking.seats_count:
        raise HTTPException(status_code=400, detail="Недостаточно свободных мест")

    new_booking = Booking(
        trip_id=booking.trip_id,
        passenger_id=booking.passenger_id,
        seats_count=booking.seats_count,
        status="pending"
    )
    db.add(new_booking)
    db.commit()
    db.refresh(new_booking)
    return {"status": "success", "booking_id": new_booking.id}

@app.get("/api/v1/bookings", summary="Получить все бронирования")
def get_all_bookings(db: Session = Depends(get_db)):
    bookings = db.query(Booking).all()
    results = []
    for b in bookings:
        trip = db.query(Trip).filter(Trip.id == b.trip_id).first()
        passenger = db.query(User).filter(User.id == b.passenger_id).first()
        results.append({
            "id": b.id,
            "trip_id": b.trip_id,
            "driver_id": trip.driver_id if trip else None,
            "passenger_id": b.passenger_id,
            "passenger_name": passenger.full_name if passenger else "Пассажир",
            "route": f"{trip.departure_point} → {trip.destination_point}" if trip else f"Поездка #{b.trip_id}",
            "departure_time": trip.departure_time if trip else "",
            "pickup_point": trip.pickup_point if trip else "",
            "dropoff_point": trip.dropoff_point if trip else "",
            "seats_count": b.seats_count,
            "status": b.status,
            "trip_status": trip.status if trip else "active"
        })
    return results


@app.get("/api/v1/users/{user_id}/completed-trips", summary="Список завершённых поездок для оценки")
def get_completed_trips(user_id: int, db: Session = Depends(get_db)):
    results = []

    # 1. Если пользователь был пассажиром и завершил свою бронь (или водитель завершил всю поездку)
    passenger_bookings = db.query(Booking).filter(
        Booking.passenger_id == user_id,
        Booking.status == "completed"
    ).all()
    for b in passenger_bookings:
        trip = db.query(Trip).filter(Trip.id == b.trip_id).first()
        if trip:
            driver = db.query(User).filter(User.id == trip.driver_id).first()
            results.append({
                "trip_id": trip.id,
                "route": f"{trip.departure_point} → {trip.destination_point}",
                "target_id": trip.driver_id,
                "target_name": f"Водитель: {driver.full_name}" if driver else "Водитель"
            })

    # 2. Если пользователь был водителем и завершил поездку
    driver_trips = db.query(Trip).filter(
        Trip.driver_id == user_id,
        Trip.status == "completed"
    ).all()
    for t in driver_trips:
        bookings = db.query(Booking).filter(
            Booking.trip_id == t.id,
            Booking.status == "completed"
        ).all()
        seen = set()
        for b in bookings:
            if b.passenger_id not in seen:
                seen.add(b.passenger_id)
                passenger = db.query(User).filter(User.id == b.passenger_id).first()
                results.append({
                    "trip_id": t.id,
                    "route": f"{t.departure_point} → {t.destination_point}",
                    "target_id": b.passenger_id,
                    "target_name": f"Пассажир: {passenger.full_name}" if passenger else "Пассажир"
                })

    return results



@app.patch("/api/v1/bookings/{booking_id}/status", summary="Одобрить или отклонить заявку в БД")
def handle_booking(booking_id: int, action: str = Query(...), db: Session = Depends(get_db)):
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    if booking.status != "pending":
        raise HTTPException(status_code=400, detail="Заявка уже обработана")

    trip = db.query(Trip).filter(Trip.id == booking.trip_id).first()
    if action == "approve":
        if not trip or trip.free_seats < booking.seats_count:
            booking.status = "rejected"
            db.commit()
            raise HTTPException(status_code=400, detail="Места закончились")
        booking.status = "confirmed"
        trip.free_seats -= booking.seats_count
        db.commit()
        return {"status": "success", "message": "Заявка одобрена и сохранена в БД"}
    elif action == "reject":
        booking.status = "rejected"
        db.commit()
        return {"status": "success", "message": "Заявка отклонена"}

    raise HTTPException(status_code=400, detail="Неверное действие")


@app.post("/api/v1/bookings/{booking_id}/complete", summary="Пассажир завершает свою часть поездки")
def complete_passenger_booking(booking_id: int, db: Session = Depends(get_db)):
    booking = db.query(Booking).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Бронирование не найдено")
    if booking.status == "completed":
        raise HTTPException(status_code=400, detail="Поездка для этого пассажира уже завершена")
    if booking.status != "confirmed":
        raise HTTPException(status_code=400, detail="Можно завершить только подтверждённую поездку")

    # Завершаем ТОЛЬКО бронь этого пассажира; поездка водителя остаётся active
    booking.status = "completed"

    passenger = db.query(User).filter(User.id == booking.passenger_id).first()
    if passenger:
        passenger.bonus_points += 10

    db.commit()
    return {
        "status": "success",
        "message": "Ваша поездка завершена! Водитель продолжает маршрут."
    }


@app.post("/api/v1/trips/{trip_id}/complete", summary="Водитель завершает всю поездку и получает список пассажиров")
def complete_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = db.query(Trip).filter(Trip.id == trip_id, Trip.status == "active").first()
    if not trip:
        raise HTTPException(status_code=400, detail="Активная поездка не найдена")

    trip.status = "completed"

    driver = db.query(User).filter(User.id == trip.driver_id).first()
    if driver:
        driver.bonus_points += 20
        badges = [b for b in driver.badges.split(",") if b]
        if "Эко-герой" not in badges:
            badges.append("Эко-герой")
            driver.badges = ",".join(badges)

    # Собираем всех пассажиров, ехавших в этой поездке (и тех, кто ещё в пути, и тех, кто вышел раньше)
    trip_bookings = db.query(Booking).filter(
        Booking.trip_id == trip_id,
        Booking.status.in_(["confirmed", "completed"])
    ).all()

    passengers_to_rate = []
    seen_ids = set()
    for b in trip_bookings:
        passenger = db.query(User).filter(User.id == b.passenger_id).first()
        if passenger:
            if b.status == "confirmed":
                b.status = "completed"
                passenger.bonus_points += 10
            if passenger.id not in seen_ids:
                seen_ids.add(passenger.id)
                passengers_to_rate.append({
                    "passenger_id": passenger.id,
                    "full_name": passenger.full_name,
                    "seats_count": b.seats_count
                })

    db.commit()
    return {
        "status": "success",
        "message": "Поездка завершена! Оцените пассажиров.",
        "passengers": passengers_to_rate
    }


@app.post("/api/v1/reviews/create", summary="Сохранить отзыв в БД и обновить рейтинг")
def create_review(review: ReviewCreate, db: Session = Depends(get_db)):
    if not (1 <= review.rating <= 5):
        raise HTTPException(status_code=400, detail="Оценка должна быть от 1 до 5")

    new_rev = Review(**review.dict())
    db.add(new_rev)
    db.flush()

    target_user = db.query(User).filter(User.id == review.target_id).first()
    if target_user:
        # 1. Прибавляем 1, 2, 3, 4 или 5 бонусных баллов
        target_user.bonus_points += review.rating

        # 2. Считаем среднее арифметическое с учётом начального балла 5.00
        all_ratings = [r.rating for r in db.query(Review).filter(Review.target_id == review.target_id).all()]
        total_sum = 5.0 + sum(all_ratings)
        total_count = 1 + len(all_ratings)
        target_user.rating = round(total_sum / total_count, 2)

    db.commit()
    return {"status": "success", "message": "Отзыв сохранён, баллы и рейтинг обновлены"}
