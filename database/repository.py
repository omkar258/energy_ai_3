"""
Database Repository Layer
=========================
CRUD operations for database models.

Author: AI System Architect
Purpose: Clean data access layer
"""

from sqlalchemy.orm import Session
from sqlalchemy import desc, and_, or_, insert
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta

from database.models import (
    EnergyConsumption, Outage, Prediction, Alert, AnalysisRun
)


class EnergyRepository:
    """Repository for energy consumption data operations."""
    
    @staticmethod
    def create_energy_record(
        db: Session,
        date: datetime,
        region: str,
        demand_mw: float
    ) -> EnergyConsumption:
        """Create new energy consumption record."""
        record = EnergyConsumption(
            date=date,
            region=region,
            demand_mw=demand_mw
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record
    
    @staticmethod
    def bulk_create_energy_records(
        db: Session,
        records: List[Dict[str, Any]]
    ) -> int:
        """Bulk create energy consumption records."""
        if not records:
            return 0

        # Use Core INSERT in batches for performance and lower memory usage
        batch_size = 500
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            db.execute(insert(EnergyConsumption), batch)

        db.commit()
        return len(records)
    
    @staticmethod
    def get_by_region_and_date_range(
        db: Session,
        region: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[EnergyConsumption]:
        """Get energy records by region and date range."""
        query = db.query(EnergyConsumption)
        
        if region:
            query = query.filter(EnergyConsumption.region == region)
        if start_date:
            query = query.filter(EnergyConsumption.date >= start_date)
        if end_date:
            query = query.filter(EnergyConsumption.date <= end_date)
        
        return query.order_by(EnergyConsumption.date).all()
    
    @staticmethod
    def get_peak_demand(db: Session) -> Optional[EnergyConsumption]:
        """Get record with peak demand."""
        return db.query(EnergyConsumption)\
            .order_by(desc(EnergyConsumption.demand_mw))\
            .first()
    
    @staticmethod
    def get_all(db: Session, limit: Optional[int] = None) -> List[EnergyConsumption]:
        """Get all energy records."""
        query = db.query(EnergyConsumption).order_by(desc(EnergyConsumption.date))
        if limit is not None:
            query = query.limit(limit)
        return query.all()
    
    @staticmethod
    def get_all_energy_records(db: Session, limit: Optional[int] = None) -> List[EnergyConsumption]:
        """Alias for get_all - for API compatibility."""
        return EnergyRepository.get_all(db, limit)
    
    @staticmethod
    def get_by_region(db: Session, region: str, limit: Optional[int] = None) -> List[EnergyConsumption]:
        """Get energy records by region."""
        query = db.query(EnergyConsumption)\
            .filter(EnergyConsumption.region == region)\
            .order_by(desc(EnergyConsumption.date))
        if limit is not None:
            query = query.limit(limit)
        return query.all()

    @staticmethod
    def get_paginated(
        db: Session,
        offset: int,
        page_size: int,
        region: Optional[str] = None
    ) -> tuple[List[EnergyConsumption], int]:
        """Get paginated energy records and total count directly from DB."""
        base_query = db.query(EnergyConsumption)
        if region:
            base_query = base_query.filter(EnergyConsumption.region == region)

        total = base_query.count()
        records = base_query.order_by(desc(EnergyConsumption.date))\
            .offset(offset)\
            .limit(page_size)\
            .all()
        return records, total


class OutageRepository:
    """Repository for outage data operations."""
    
    @staticmethod
    def create_outage(
        db: Session,
        region: str,
        outage_count: int,
        total_duration_hours: float,
        individual_durations: Optional[List[float]] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        cause: Optional[str] = None,
        affected_customers: Optional[int] = None
    ) -> Outage:
        """Create new outage record."""
        outage = Outage(
            region=region,
            outage_count=outage_count,
            total_duration_hours=total_duration_hours,
            individual_durations=individual_durations or [],
            start_date=start_date,
            end_date=end_date,
            cause=cause,
            affected_customers=affected_customers
        )
        db.add(outage)
        db.commit()
        db.refresh(outage)
        return outage
    
    @staticmethod
    def bulk_create_outages(
        db: Session,
        records: List[Dict[str, Any]]
    ) -> int:
        """Bulk create outage records."""
        if not records:
            return 0

        batch_size = 500
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            db.execute(insert(Outage), batch)

        db.commit()
        return len(records)
    
    @staticmethod
    def get_by_region(db: Session, region: str) -> List[Outage]:
        """Get all outages for a specific region."""
        return db.query(Outage)\
            .filter(Outage.region == region)\
            .order_by(desc(Outage.created_at))\
            .all()
    
    @staticmethod
    def get_recent_outages(db: Session, days: int = 30) -> List[Outage]:
        """Get outages from last N days."""
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        return db.query(Outage)\
            .filter(Outage.created_at >= cutoff_date)\
            .order_by(desc(Outage.created_at))\
            .all()
    
    @staticmethod
    def get_all(db: Session, limit: Optional[int] = None) -> List[Outage]:
        """Get all outage records."""
        query = db.query(Outage).order_by(desc(Outage.created_at))
        if limit is not None:
            query = query.limit(limit)
        return query.all()
    
    @staticmethod
    def get_all_outage_records(db: Session, limit: Optional[int] = None) -> List[Outage]:
        """Alias for get_all - for API compatibility."""
        return OutageRepository.get_all(db, limit)
    
    @staticmethod
    def bulk_create_outage_records(db: Session, records: List[Dict[str, Any]]) -> int:
        """Alias for bulk_create_outages - for API compatibility."""
        return OutageRepository.bulk_create_outages(db, records)


class PredictionRepository:
    """Repository for prediction data operations."""
    
    @staticmethod
    def create_prediction(
        db: Session,
        prediction_type: str,
        region: str,
        predicted_date: datetime,
        predicted_value: float,
        confidence_lower: Optional[float] = None,
        confidence_upper: Optional[float] = None,
        model_version: Optional[str] = None,
        additional_metadata: Optional[Dict] = None
    ) -> Prediction:
        """Create new prediction record."""
        prediction = Prediction(
            prediction_type=prediction_type,
            region=region,
            predicted_date=predicted_date,
            predicted_value=predicted_value,
            confidence_lower=confidence_lower,
            confidence_upper=confidence_upper,
            model_version=model_version,
            additional_metadata=additional_metadata
        )
        db.add(prediction)
        db.commit()
        db.refresh(prediction)
        return prediction
    
    @staticmethod
    def bulk_create_predictions(
        db: Session,
        records: List[Dict[str, Any]]
    ) -> int:
        """Bulk create prediction records."""
        if not records:
            return 0

        batch_size = 500
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            db.execute(insert(Prediction), batch)

        db.commit()
        return len(records)
    
    @staticmethod
    def get_forecasts(
        db: Session,
        region: Optional[str] = None,
        start_date: Optional[datetime] = None
    ) -> List[Prediction]:
        """Get forecast predictions."""
        query = db.query(Prediction)\
            .filter(Prediction.prediction_type == 'forecast')
        
        if region:
            query = query.filter(Prediction.region == region)
        if start_date:
            query = query.filter(Prediction.predicted_date >= start_date)
        
        return query.order_by(Prediction.predicted_date).all()
    
    @staticmethod
    def get_recent_predictions(db: Session, limit: int = 10) -> List[Prediction]:
        """Get recent predictions."""
        return db.query(Prediction)\
            .order_by(desc(Prediction.created_at))\
            .limit(limit)\
            .all()


class AlertRepository:
    """Repository for alert operations."""
    
    @staticmethod
    def create_alert(
        db: Session,
        alert_type: str,
        severity: str,
        title: str,
        message: str,
        region: Optional[str] = None,
        threshold_value: Optional[float] = None,
        actual_value: Optional[float] = None,
        additional_metadata: Optional[Dict] = None,
        metadata: Optional[Dict] = None
    ) -> Alert:
        """Create new alert.

        Accepts both `additional_metadata` and legacy `metadata` for compatibility.
        """
        if additional_metadata is None and metadata is not None:
            additional_metadata = metadata

        alert = Alert(
            alert_type=alert_type,
            severity=severity,
            region=region,
            title=title,
            message=message,
            threshold_value=threshold_value,
            actual_value=actual_value,
            additional_metadata=additional_metadata
        )
        db.add(alert)
        db.commit()
        db.refresh(alert)
        return alert
    
    @staticmethod
    def get_active_alerts(db: Session) -> List[Alert]:
        """Get all active (unresolved) alerts."""
        return db.query(Alert)\
            .filter(Alert.is_resolved == 0)\
            .order_by(desc(Alert.created_at))\
            .all()
    
    @staticmethod
    def resolve_alert(db: Session, alert_id: int) -> Optional[Alert]:
        """Mark alert as resolved."""
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        if alert:
            alert.is_resolved = 1
            alert.resolved_at = datetime.utcnow()
            db.commit()
            db.refresh(alert)
        return alert
    
    @staticmethod
    def get_alerts_by_severity(
        db: Session,
        severity: str
    ) -> List[Alert]:
        """Get alerts by severity level."""
        return db.query(Alert)\
            .filter(Alert.severity == severity)\
            .order_by(desc(Alert.created_at))\
            .all()
    
    @staticmethod
    def get_by_severity(db: Session, severity: str, limit: int = 100) -> List[Alert]:
        """Alias for get_alerts_by_severity with limit."""
        return db.query(Alert)\
            .filter(Alert.severity == severity)\
            .order_by(desc(Alert.created_at))\
            .limit(limit)\
            .all()
    
    @staticmethod
    def get_all_alerts(db: Session, limit: int = 100) -> List[Alert]:
        """Get all alerts."""
        return db.query(Alert)\
            .order_by(desc(Alert.created_at))\
            .limit(limit)\
            .all()


class AnalysisRunRepository:
    """Repository for analysis run tracking."""
    
    @staticmethod
    def create_run(
        db: Session,
        run_type: str
    ) -> AnalysisRun:
        """Create new analysis run record."""
        run = AnalysisRun(
            run_type=run_type,
            status='started'
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
    
    @staticmethod
    def update_run(
        db: Session,
        run_id: int,
        status: str,
        **kwargs
    ) -> Optional[AnalysisRun]:
        """Update analysis run with results."""
        run = db.query(AnalysisRun).filter(AnalysisRun.id == run_id).first()
        if run:
            run.status = status
            if status == 'completed':
                run.completed_at = datetime.utcnow()
                if run.started_at:
                    delta = run.completed_at - run.started_at
                    run.execution_time_seconds = delta.total_seconds()
            
            # Update additional fields
            for key, value in kwargs.items():
                if hasattr(run, key):
                    setattr(run, key, value)
            
            db.commit()
            db.refresh(run)
        return run
    
    @staticmethod
    def get_recent_runs(db: Session, limit: int = 10) -> List[AnalysisRun]:
        """Get recent analysis runs."""
        return db.query(AnalysisRun)\
            .order_by(desc(AnalysisRun.started_at))\
            .limit(limit)\
            .all()
    
    @staticmethod
    def create_analysis_run(db: Session, run_type: str, status: str = 'started') -> AnalysisRun:
        """Alias for create_run with status parameter."""
        run = AnalysisRun(run_type=run_type, status=status)
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
    
    @staticmethod
    def get_analysis_run(db: Session, run_id: int) -> Optional[AnalysisRun]:
        """Get specific analysis run by ID."""
        return db.query(AnalysisRun).filter(AnalysisRun.id == run_id).first()
    
    @staticmethod
    def update_analysis_run(db: Session, run_id: int, **kwargs) -> Optional[AnalysisRun]:
        """Alias for update_run."""
        status = kwargs.pop('status', None)
        if status:
            return AnalysisRunRepository.update_run(db, run_id, status, **kwargs)
        return AnalysisRunRepository.update_run(db, run_id, 'running', **kwargs)
