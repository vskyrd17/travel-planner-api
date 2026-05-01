from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy import create_engine, Column, Integer, String, Boolean, ForeignKey, Date
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from pydantic import BaseModel
from datetime import date
from typing import List, Optional
import requests

# Database configuration
SQLALCHEMY_DATABASE_URL = "sqlite:///./travel_planner.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- Database Models ---

class TravelProject(Base):
    """Model to store travel project details"""
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    description = Column(String)
    start_date = Column(Date)
    status = Column(String, default="upcoming")  # Project status: upcoming or completed
    places = relationship("Place", back_populates="project", cascade="all, delete-orphan")


class Place(Base):
    """Model to store specific places within a project"""
    __tablename__ = "places"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    notes = Column(String, default="")
    is_visited = Column(Boolean, default=False)
    project_id = Column(Integer, ForeignKey("projects.id"))
    project = relationship("TravelProject", back_populates="places")


# Initialize database tables
Base.metadata.create_all(bind=engine)

# --- Pydantic Schemas for Data Validation ---

class PlaceCreate(BaseModel):
    name: str
    notes: Optional[str] = ""


class PlaceOut(BaseModel):
    id: int
    name: str
    notes: str
    is_visited: bool

    class Config:
        from_attributes = True


class ProjectCreate(BaseModel):
    name: str
    description: str
    start_date: date


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    start_date: date
    status: str
    places: List[PlaceOut] = []

    class Config:
        from_attributes = True


# --- API Setup ---
app = FastAPI(title="Travel Planner API")

# Dependency to get database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# --- Business Logic & Verification ---

def check_art_institute_api(place_name: str):
    """External API check: verify if the place exists in Chicago Art Institute database"""
    url = f"https://api.artic.edu/api/v1/artworks/search?q={place_name}"
    try:
        response = requests.get(url, timeout=5)
        data = response.json()
        return bool(data.get("data"))  # Returns True if any data is found
    except:
        return False

def update_project_status(db: Session, project_id: int):
    """Auto-update project status to 'completed' if all places are visited"""
    project = db.query(TravelProject).filter(TravelProject.id == project_id).first()
    if project and project.places:
        all_visited = all(p.is_visited for p in project.places)
        project.status = "completed" if all_visited else "upcoming"
        db.commit()

# --- API Endpoints (CRUD) ---

@app.post("/projects/", response_model=ProjectOut)
def create_project(project: ProjectCreate, db: Session = Depends(get_db)):
    """Create a new travel project"""
    new_trip = TravelProject(**project.model_dump())
    db.add(new_trip)
    db.commit()
    db.refresh(new_trip)
    return new_trip


@app.get("/projects/", response_model=List[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    """Retrieve a list of all travel projects"""
    return db.query(TravelProject).all()


@app.post("/projects/{project_id}/places/", response_model=PlaceOut)
def add_place(project_id: int, place_data: PlaceCreate, db: Session = Depends(get_db)):
    """Add a new place to a specific project with validation"""
    project = db.query(TravelProject).filter(TravelProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Limit check: maximum 10 places per project
    if len(project.places) >= 10:
        raise HTTPException(status_code=400, detail="Maximum 10 places reached")

    # Verification via third-party API
    if not check_art_institute_api(place_data.name):
        raise HTTPException(status_code=400, detail="Place not found in Chicago Art API")

    db_place = Place(**place_data.model_dump(), project_id=project_id)
    db.add(db_place)
    db.commit()
    db.refresh(db_place)

    update_project_status(db, project_id)
    return db_place


@app.patch("/places/{place_id}/visit")
def toggle_visit(place_id: int, db: Session = Depends(get_db)):
    """Toggle the 'visited' status of a place and update project status"""
    db_place = db.query(Place).filter(Place.id == place_id).first()
    if not db_place:
        raise HTTPException(status_code=404, detail="Place not found")

    db_place.is_visited = not db_place.is_visited
    db.commit()
    update_project_status(db, db_place.project_id)
    return {"is_visited": db_place.is_visited}


@app.delete("/projects/{project_id}")
def delete_project(project_id: int, db: Session = Depends(get_db)):
    """Remove a project from the database"""
    project = db.query(TravelProject).filter(TravelProject.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    db.delete(project)
    db.commit()
    return {"message": "Deleted successfully"}