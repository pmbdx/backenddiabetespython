import uvicorn
import os
from datetime import datetime
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# --- IMPORTACIONES DE BASE DE DATOS (SQLAlchemy) ---
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.orm import sessionmaker, Session, declarative_base

# ==========================================
# 1. CONFIGURACIÓN DE LA BASE DE DATOS
# ==========================================

# Busca la URL de la base de datos en las variables de entorno (para Fly.io)
# Si no existe, usa un archivo local llamado "encuestas.db" (SQLite)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./encuestas.db")

# Corrección pequeña para Fly.io (usa 'postgres://' pero SQLAlchemy necesita 'postgresql://')
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# Argumentos especiales solo si usamos SQLite local
connect_args = {"check_same_thread": False} if "sqlite" in DATABASE_URL else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ==========================================
# 2. MODELOS (TABLAS Y DATOS)
# ==========================================

# A. Modelo SQL (La tabla que se crea en la base de datos)
class SurveyResponseSQL(Base):
    __tablename__ = "survey_responses"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Campos de la encuesta
    age_range = Column(String)
    sex = Column(String)
    weight_kg = Column(Float)
    height_cm = Column(Float)
    waist_size = Column(Float)
    family_diabetes = Column(String)
    physical_activity_days = Column(String)
    sitting_hours = Column(String)
    sugary_drinks_freq = Column(String)
    vegetables_freq = Column(String)
    fast_food_freq = Column(String)
    acanthosis_nigricans = Column(String)
    
    # Guardamos también el resultado calculado
    calculated_score = Column(Integer)
    calculated_risk = Column(String)

# B. Modelo Pydantic (Lo que recibimos del Frontend)
class SurveySubmission(BaseModel):
    age_range: str
    sex: str
    weight_kg: float
    height_cm: float
    waist_size: float
    family_diabetes: str
    physical_activity_days: str
    sitting_hours: str
    sugary_drinks_freq: str
    vegetables_freq: str
    fast_food_freq: str
    acanthosis_nigricans: str

# C. Crea las tablas automáticamente si no existen
Base.metadata.create_all(bind=engine)

# ==========================================
# 3. CONFIGURACIÓN DE LA APP
# ==========================================
app = FastAPI()

origins = [
    "http://localhost:5173",
    "https://tu-app-en-fly.fly.dev" # Aquí pondrás tu URL de Fly.io en el futuro
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependencia para obtener la sesión de la BD en cada petición
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Lógica de BMI
def calculate_bmi(weight_kg: float, height_cm: float) -> float:
    if height_cm == 0:
        return 0.0
    height_m = height_cm / 100
    return weight_kg / (height_m * height_m)

# ==========================================
# 4. ENDPOINT PRINCIPAL
# ==========================================
@app.post("/submit")
def submit_survey(data: SurveySubmission, db: Session = Depends(get_db)):
    score = 0
    
    # --- CALCULAR PUNTAJE ---
    # 1. Edad
    if data.age_range == "40 a 49 años": score += 1
    elif data.age_range == "50 a 59 años": score += 2
    elif data.age_range == "60 años o más": score += 3

    # 2. BMI
    bmi = calculate_bmi(data.weight_kg, data.height_cm)
    if 25 <= bmi < 30: score += 1
    elif bmi >= 30: score += 3

    # 3. Cintura
    if data.sex == "Hombre" and data.waist_size > 94: score += 3
    elif data.sex == "Mujer" and data.waist_size > 80: score += 3
    elif data.waist_size > 100: score += 4

    # 4. Antecedentes
    if data.family_diabetes == "Sí": score += 5

    # 5. Actividad Física
    if data.physical_activity_days == "Ningún día": score += 2

    # 6. Acantosis
    if data.acanthosis_nigricans == "Sí": score += 5 

    # 7. Hábitos
    if "5 o más" in data.fast_food_freq: score += 2
    if "Diario" in data.sugary_drinks_freq: score += 2

    # --- DETERMINAR RIESGO ---
    risk_level = "Bajo"
    message = "Tus hábitos parecen saludables. ¡Sigue así!"

    if 7 <= score <= 11:
        risk_level = "Medio"
        message = "Tienes algunos factores de riesgo. Considera mejorar tu dieta y actividad física."
    elif 12 <= score <= 14:
        risk_level = "Alto"
        message = "Tu riesgo es considerable. Sería recomendable realizar un chequeo médico."
    elif score >= 15:
        risk_level = "Muy Alto"
        message = "Tienes múltiples factores de riesgo elevados. Te sugerimos visitar a un médico pronto."

    # --- GUARDAR EN BASE DE DATOS ---
    new_survey = SurveyResponseSQL(
        age_range=data.age_range,
        sex=data.sex,
        weight_kg=data.weight_kg,
        height_cm=data.height_cm,
        waist_size=data.waist_size,
        family_diabetes=data.family_diabetes,
        physical_activity_days=data.physical_activity_days,
        sitting_hours=data.sitting_hours,
        sugary_drinks_freq=data.sugary_drinks_freq,
        vegetables_freq=data.vegetables_freq,
        fast_food_freq=data.fast_food_freq,
        acanthosis_nigricans=data.acanthosis_nigricans,
        calculated_score=score,
        calculated_risk=risk_level
    )
    
    db.add(new_survey)
    db.commit()
    db.refresh(new_survey)

    # Devolvemos el resultado al Frontend
    return {
        "id": new_survey.id, # Ahora devolvemos el ID de la BD
        "score": score,
        "bmi": round(bmi, 2),
        "risk_level": risk_level,
        "message": message
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)