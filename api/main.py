"""
FastAPI Main Application
=========================
REST API for Energy AI System with comprehensive endpoints.
"""

from datetime import datetime
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
import math
from fastapi.openapi.utils import get_openapi

from config.settings import get_settings
from database.connection import init_database, db_manager
from database import repository
from api import schemas
from api.dependencies import get_db, verify_api_key, optional_api_key
from api.services import get_api_service


# Initialize settings
settings = get_settings()

# Create FastAPI app
app = FastAPI(
    title="Energy AI System API",
    description="REST API for AI-powered energy consumption and outage analysis",
    version="2.5.0",
    docs_url="/docs",
    redoc_url="/redoc"
)


def custom_openapi():
    """Generate OpenAPI schema with an apiKey security scheme for Swagger UI.

    This injects an `X-API-Key` apiKey security scheme into the OpenAPI
    components so the Swagger UI shows the "Authorize" button.
    """
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    # Add apiKey security scheme only when configured in settings
    try:
        from config.settings import get_settings
        _settings = get_settings()
    except Exception:
        _settings = None

    if _settings and getattr(_settings, "api_key", None):
        components = openapi_schema.setdefault("components", {})
        security_schemes = components.setdefault("securitySchemes", {})
        security_schemes["X-API-Key"] = {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key"
        }

    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=settings.cors_allow_methods,
    allow_headers=settings.cors_allow_headers,
)


# ============================================================================
# Startup/Shutdown Events
# ============================================================================

@app.on_event("startup")
async def startup_event():
    """Initialize database on startup."""
    init_database()


# ============================================================================
# Root & Health Endpoints
# ============================================================================

@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Energy AI System API",
        "version": "2.5.0",
        "status": "operational",
        "documentation": "/docs",
        "health_check": "/health"
    }


@app.get("/health", response_model=schemas.HealthResponse, tags=["Health"])
async def health_check(db: Session = Depends(get_db)):
    """
    Health check endpoint.
    
    Returns system health status including database connectivity.
    """
    db_status = "healthy" if db_manager.health_check() else "unhealthy"
    
    return schemas.HealthResponse(
        status="healthy",
        version="2.5.0",
        timestamp=datetime.now(),
        database=db_status
    )


# ============================================================================
# Energy Data Endpoints
# ============================================================================

@app.post(
    "/api/v1/energy/upload",
    response_model=schemas.FileUploadResponse,
    tags=["Energy Data"],
    dependencies=[Depends(verify_api_key)]
)
async def upload_energy_data(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload energy consumption data (CSV format).
    
    Expected CSV columns: date, region, demand_mw
    """
    if not file.filename.endswith('.csv'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only CSV files are supported"
        )
    
    service = get_api_service()
    content = await file.read()
    
    processed, saved, errors, proc_time = await service.process_energy_file(
        content, file.filename, db
    )
    
    return schemas.FileUploadResponse(
        filename=file.filename,
        records_processed=processed,
        records_saved=saved,
        errors=errors,
        processing_time_seconds=proc_time
    )


@app.get(
    "/api/v1/energy/records",
    response_model=schemas.PaginatedResponse[schemas.EnergyRecordResponse],
    tags=["Energy Data"]
)
async def get_energy_records(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=1000, description="Items per page"),
    region: Optional[str] = Query(None, description="Filter by region"),
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """
    Get energy consumption records with pagination.
    
    Supports filtering by region.
    """
    # Calculate offset
    offset = (page - 1) * page_size
    
    # Paginate directly in DB for better performance on large datasets
    records, total = repository.EnergyRepository.get_paginated(
        db=db,
        offset=offset,
        page_size=page_size,
        region=region
    )
    
    return schemas.PaginatedResponse(
        items=[schemas.EnergyRecordResponse.model_validate(r) for r in records],
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size) if total > 0 else 0
    )


@app.get(
    "/api/v1/energy/peak",
    tags=["Energy Data"]
)
async def get_peak_demand(
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get peak energy demand analysis."""
    peak_record = repository.EnergyRepository.get_peak_demand(db)
    
    if not peak_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No energy records found"
        )
    
    return {
        "peak_demand_mw": peak_record.demand_mw,
        "date": peak_record.date,
        "region": peak_record.region,
        "record_id": peak_record.id
    }


@app.get(
    "/api/v1/energy/stats",
    response_model=schemas.EnergyStatsResponse,
    tags=["Energy Data"]
)
async def get_energy_stats(
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get energy consumption statistics."""
    records = repository.EnergyRepository.get_all_energy_records(db)
    
    if not records:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No energy records found"
        )
    
    # Calculate stats
    regions = list(set(r.region for r in records))
    dates = [r.date for r in records]
    demands = [r.demand_mw for r in records]
    
    peak_record = max(records, key=lambda r: r.demand_mw)
    
    return schemas.EnergyStatsResponse(
        total_records=len(records),
        regions=regions,
        date_range={"start": min(dates), "end": max(dates)},
        peak_demand={
            "value_mw": peak_record.demand_mw,
            "date": peak_record.date,
            "region": peak_record.region
        },
        average_demand=sum(demands) / len(demands),
        total_demand=sum(demands)
    )


# ============================================================================
# Outage Data Endpoints
# ============================================================================

@app.post(
    "/api/v1/outages/upload",
    response_model=schemas.FileUploadResponse,
    tags=["Outages"],
    dependencies=[Depends(verify_api_key)]
)
async def upload_outage_data(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload outage data (JSON format).
    
    Expected JSON structure: {"outages": [{region, outage_count, total_duration_hours, ...}]}
    """
    if not file.filename.endswith('.json'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only JSON files are supported"
        )
    
    service = get_api_service()
    content = await file.read()
    
    processed, saved, errors, proc_time = await service.process_outage_file(
        content, file.filename, db
    )
    
    return schemas.FileUploadResponse(
        filename=file.filename,
        records_processed=processed,
        records_saved=saved,
        errors=errors,
        processing_time_seconds=proc_time
    )


@app.get(
    "/api/v1/outages/records",
    response_model=List[schemas.OutageRecordResponse],
    tags=["Outages"]
)
async def get_outage_records(
    region: Optional[str] = Query(None, description="Filter by region"),
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get outage records, optionally filtered by region."""
    if region:
        records = repository.OutageRepository.get_by_region(db, region)
    else:
        records = repository.OutageRepository.get_all_outage_records(db)
    
    return [schemas.OutageRecordResponse.model_validate(r) for r in records]


@app.get(
    "/api/v1/outages/stats",
    response_model=schemas.OutageStatsResponse,
    tags=["Outages"]
)
async def get_outage_stats(
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get outage statistics."""
    records = repository.OutageRepository.get_all_outage_records(db)
    
    if not records:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No outage records found"
        )
    
    # Calculate stats
    total_outages = sum(r.outage_count for r in records)
    regions_affected = len(set(r.region for r in records))
    total_duration = sum(r.total_duration_hours for r in records)
    avg_duration = total_duration / len(records)
    
    most_affected = max(records, key=lambda r: r.total_duration_hours)
    
    return schemas.OutageStatsResponse(
        total_outages=total_outages,
        regions_affected=regions_affected,
        total_duration_hours=total_duration,
        average_duration_hours=avg_duration,
        most_affected_region={
            "region": most_affected.region,
            "duration_hours": most_affected.total_duration_hours,
            "count": most_affected.outage_count
        }
    )


# ============================================================================
# Analysis Endpoints
# ============================================================================

@app.post(
    "/api/v1/analysis/run",
    tags=["Analysis"],
    dependencies=[Depends(verify_api_key)]
)
async def run_analysis(
    request: schemas.AnalysisRequest,
    db: Session = Depends(get_db)
):
    """
    Run comprehensive system analysis.
    
    Includes peak demand analysis, outage analysis, optional ML predictions and alerts.
    """
    service = get_api_service()
    
    try:
        results = service.run_comprehensive_analysis(
            db,
            include_predictions=request.include_predictions,
            include_alerts=request.include_alerts,
            forecast_days=request.forecast_days
        )
        return results
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Analysis failed: {str(e)}"
        )


@app.get(
    "/api/v1/analysis/results/{run_id}",
    tags=["Analysis"]
)
async def get_analysis_results(
    run_id: int,
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get results from a specific analysis run."""
    run = repository.AnalysisRunRepository.get_analysis_run(db, run_id)
    
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis run {run_id} not found"
        )
    
    return {
        "run_id": run.id,
        "run_type": run.run_type,
        "status": run.status,
        "peak_demand_mw": run.peak_demand_mw,
        "peak_region": run.peak_region,
        "total_outages": run.total_outages,
        "alerts_generated": run.alerts_generated,
        "execution_time_seconds": run.execution_time_seconds,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "summary": run.additional_metadata
    }


@app.get(
    "/api/v1/analysis/history",
    tags=["Analysis"]
)
async def get_analysis_history(
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get history of analysis runs."""
    runs = repository.AnalysisRunRepository.get_recent_runs(db, limit=limit)
    
    return [
        {
            "run_id": run.id,
            "run_type": run.run_type,
            "status": run.status,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
            "execution_time_seconds": run.execution_time_seconds
        }
        for run in runs
    ]


# ============================================================================
# Prediction Endpoints
# ============================================================================

@app.post(
    "/api/v1/predictions/forecast",
    tags=["Predictions"],
    dependencies=[Depends(verify_api_key)]
)
async def generate_forecast(
    request: schemas.ForecastRequest,
    db: Session = Depends(get_db)
):
    """
    Generate demand forecasts.
    
    Provides forecasts for specified region or all regions.
    """
    service = get_api_service()
    
    try:
        forecasts = service.generate_forecasts(
            db,
            region=request.region,
            forecast_days=request.forecast_days
        )
        return {"forecasts": forecasts, "count": len(forecasts)}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Forecast generation failed: {str(e)}"
        )


@app.post(
    "/api/v1/predictions/anomalies",
    tags=["Predictions"],
    dependencies=[Depends(verify_api_key)]
)
async def detect_anomalies(
    request: schemas.AnomalyDetectionRequest,
    db: Session = Depends(get_db)
):
    """
    Detect anomalies in energy consumption data.
    
    Uses ML-based anomaly detection to identify unusual patterns.
    """
    service = get_api_service()
    
    try:
        anomalies = service.detect_anomalies(
            db,
            contamination=request.contamination
        )
        
        # Filter by minimum severity
        severity_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        min_level = severity_order.get(request.min_severity.lower(), 1)
        
        filtered_anomalies = [
            a for a in anomalies
            if severity_order.get(a.get('severity', 'low').lower(), 0) >= min_level
        ]
        
        return {"anomalies": filtered_anomalies, "count": len(filtered_anomalies)}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Anomaly detection failed: {str(e)}"
        )


@app.get(
    "/api/v1/predictions/latest",
    response_model=List[schemas.PredictionResponse],
    tags=["Predictions"]
)
async def get_latest_predictions(
    limit: int = Query(10, ge=1, le=100),
    prediction_type: Optional[str] = Query(None, description="Filter by type: forecast or anomaly"),
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get latest predictions from the database."""
    predictions = repository.PredictionRepository.get_recent_predictions(db, limit=limit)
    
    if prediction_type:
        predictions = [p for p in predictions if p.prediction_type == prediction_type]
    
    return [schemas.PredictionResponse.model_validate(p) for p in predictions]


# ============================================================================
# Alert Endpoints
# ============================================================================

@app.get(
    "/api/v1/alerts/active",
    response_model=List[schemas.AlertResponse],
    tags=["Alerts"]
)
async def get_active_alerts(
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get all active (unresolved) alerts."""
    alerts = repository.AlertRepository.get_active_alerts(db)
    return [schemas.AlertResponse.model_validate(a) for a in alerts]


@app.get(
    "/api/v1/alerts/history",
    response_model=List[schemas.AlertResponse],
    tags=["Alerts"]
)
async def get_alert_history(
    limit: int = Query(50, ge=1, le=500),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get alert history."""
    if severity:
        alerts = repository.AlertRepository.get_by_severity(db, severity, limit=limit)
    else:
        alerts = repository.AlertRepository.get_all_alerts(db, limit=limit)
    
    return [schemas.AlertResponse.model_validate(a) for a in alerts]


@app.patch(
    "/api/v1/alerts/{alert_id}/resolve",
    response_model=schemas.AlertResponse,
    tags=["Alerts"],
    dependencies=[Depends(verify_api_key)]
)
async def resolve_alert(
    alert_id: int,
    request: schemas.AlertResolveRequest,
    db: Session = Depends(get_db)
):
    """Resolve an active alert."""
    alert = repository.AlertRepository.resolve_alert(db, alert_id)
    
    if not alert:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert {alert_id} not found"
        )
    
    return schemas.AlertResponse.model_validate(alert)


@app.get(
    "/api/v1/alerts/stats",
    response_model=schemas.AlertStatsResponse,
    tags=["Alerts"]
)
async def get_alert_stats(
    db: Session = Depends(get_db),
    api_key: str = Depends(optional_api_key)
):
    """Get alert statistics."""
    service = get_api_service()
    stats = service.get_alert_statistics(db)
    
    # Get recent alerts
    recent_alerts = repository.AlertRepository.get_all_alerts(db, limit=5)
    
    return schemas.AlertStatsResponse(
        total_alerts=stats['total_alerts'],
        active_alerts=stats['active_alerts'],
        resolved_alerts=stats['resolved_alerts'],
        by_severity=stats['by_severity'],
        by_type=stats['by_type'],
        recent_alerts=[schemas.AlertResponse.model_validate(a) for a in recent_alerts]
    )


# ============================================================================
# Error Handlers
# ============================================================================

@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    """Custom HTTP exception handler."""
    return JSONResponse(
        status_code=exc.status_code,
        content=schemas.ErrorResponse(
            error=exc.detail,
            message=str(exc.detail),
            detail={"path": str(request.url)}
        ).model_dump()
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    """General exception handler."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=schemas.ErrorResponse(
            error="Internal Server Error",
            message=str(exc),
            detail={"path": str(request.url)}
        ).model_dump()
    )


# ============================================================================
# Main Entry Point
# ============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload
    )
