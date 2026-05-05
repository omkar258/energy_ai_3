"""
API Services
============
Business logic layer that bridges FastAPI endpoints with AI agents.
Handles file uploads, data processing, and response formatting.
"""

import io
import time
import csv
import json
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
import pandas as pd

from agents.data_agent import DataAgent
from agents.analysis_agent import AnalysisAgent
from agents.prediction_agent import PredictionAgent
from agents.alert_agent import AlertAgent
from agents.report_agent import ReportAgent

from database import repository
from models.data_models import EnergyRecord, OutageRecord
from utils.data_normalizer import detect_and_normalize


class APIService:
    """Service layer for API operations."""
    
    def __init__(self):
        """Initialize the API service with agents."""
        self.data_agent = DataAgent()
        self.analysis_agent = AnalysisAgent()
        self.prediction_agent = PredictionAgent()
        self.alert_agent = AlertAgent()
        self.report_agent = ReportAgent()
    
    # ========================================================================
    # File Upload Services
    # ========================================================================
    
    async def process_energy_file(
        self, 
        file_content: bytes, 
        filename: str, 
        db: Session
    ) -> Tuple[int, int, List[str], float]:
        """
        Process uploaded energy consumption file.
        
        Args:
            file_content: File contents as bytes
            filename: Original filename
            db: Database session
            
        Returns:
            Tuple of (records_processed, records_saved, errors, processing_time)
        """
        start_time = time.time()
        errors = []
        records_processed = 0
        records_saved = 0
        
        try:
            # Parse CSV content using pandas for flexible column handling
            content_str = file_content.decode('utf-8')
            csv_file = io.StringIO(content_str)
            try:
                df = pd.read_csv(csv_file)
            except Exception:
                # Try with fallback encoding
                csv_file = io.StringIO(content_str.encode('utf-8', errors='replace').decode('utf-8'))
                df = pd.read_csv(csv_file)

            # Normalize columns to standard schema
            norm = detect_and_normalize(df)

            records_to_save = []
            for _, row in norm.iterrows():
                records_processed += 1
                try:
                    records_to_save.append({
                        'date': row['date'].to_pydatetime() if hasattr(row['date'], 'to_pydatetime') else row['date'],
                        'region': row['region'],
                        'demand_mw': float(row['demand_mw'])
                    })
                except Exception as e:
                    errors.append(f"Row {records_processed + 1}: {str(e)}")

            # Bulk save to database
            if records_to_save:
                repository.EnergyRepository.bulk_create_energy_records(db, records_to_save)
                records_saved = len(records_to_save)
        
        except Exception as e:
            errors.append(f"File processing error: {str(e)}")
        
        processing_time = time.time() - start_time
        return records_processed, records_saved, errors, processing_time
    
    async def process_outage_file(
        self, 
        file_content: bytes, 
        filename: str, 
        db: Session
    ) -> Tuple[int, int, List[str], float]:
        """
        Process uploaded outage file (JSON).
        
        Args:
            file_content: File contents as bytes
            filename: Original filename
            db: Database session
            
        Returns:
            Tuple of (records_processed, records_saved, errors, processing_time)
        """
        start_time = time.time()
        errors = []
        records_processed = 0
        records_saved = 0
        
        try:
            # Parse JSON content
            content_str = file_content.decode('utf-8')
            data = json.loads(content_str)
            
            # Handle both {"outages": [...]} and direct array formats
            outages = data.get('outages', data) if isinstance(data, dict) else data
            
            records_to_save = []
            
            for idx, outage in enumerate(outages):
                records_processed += 1
                try:
                    record_data = {
                        'region': outage['region'],
                        'outage_count': outage['outage_count'],
                        'total_duration_hours': outage['total_duration_hours'],
                        'individual_durations': outage.get('individual_durations'),
                        'start_date': datetime.fromisoformat(outage['start_date']) if outage.get('start_date') else None,
                        'end_date': datetime.fromisoformat(outage['end_date']) if outage.get('end_date') else None,
                        'cause': outage.get('cause'),
                        'affected_customers': outage.get('affected_customers')
                    }
                    records_to_save.append(record_data)
                    
                except Exception as e:
                    errors.append(f"Record {idx + 1}: {str(e)}")
            
            # Bulk save to database
            if records_to_save:
                repository.OutageRepository.bulk_create_outage_records(db, records_to_save)
                records_saved = len(records_to_save)
        
        except Exception as e:
            errors.append(f"File processing error: {str(e)}")
        
        processing_time = time.time() - start_time
        return records_processed, records_saved, errors, processing_time
    
    # ========================================================================
    # Analysis Services
    # ========================================================================
    
    def run_comprehensive_analysis(
        self, 
        db: Session, 
        include_predictions: bool = True,
        include_alerts: bool = True,
        forecast_days: int = 7
    ) -> Dict[str, Any]:
        """
        Run comprehensive system analysis.
        
        Args:
            db: Database session
            include_predictions: Whether to include ML predictions
            include_alerts: Whether to generate alerts
            forecast_days: Number of days to forecast
            
        Returns:
            Analysis results dictionary
        """
        start_time = time.time()
        
        # Create analysis run record
        run = repository.AnalysisRunRepository.create_analysis_run(
            db, run_type='comprehensive', status='started'
        )
        
        try:
            # Get data from database
            energy_records_db = repository.EnergyRepository.get_all_energy_records(db)
            outage_records_db = repository.OutageRepository.get_all_outage_records(db)
            anomalies: List[Dict[str, Any]] = []
            
            # Convert to data models
            energy_records = [
                EnergyRecord(
                    date=r.date,
                    region=r.region,
                    demand_mw=r.demand_mw
                )
                for r in energy_records_db
            ]
            
            outage_records = [
                OutageRecord(
                    region=r.region,
                    outage_count=r.outage_count,
                    total_duration_hours=r.total_duration_hours,
                    individual_durations=r.individual_durations or []
                )
                for r in outage_records_db
            ]
            
            # Run analysis
            peak_analysis = self.analysis_agent.analyze_peak_demand(energy_records)
            outage_analysis = self.analysis_agent.analyze_outages(outage_records)
            
            # Compute number of distinct regions affected by outages
            regions_affected_count = len({r.region for r in outage_records}) if outage_records else 0

            results = {
                'peak_demand': {
                    'value_mw': peak_analysis.peak_demand_mw,
                    'date': peak_analysis.peak_date.isoformat(),
                    'region': peak_analysis.peak_region
                },
                'outages': {
                    'total_count': outage_analysis.total_outages,
                    'regions_affected': regions_affected_count,
                    'most_affected': outage_analysis.most_affected_region
                }
            }
            
            # Include predictions if requested
            if include_predictions and energy_records:
                forecasts = self.prediction_agent.forecast_demand(
                    energy_records, forecast_days=forecast_days
                )
                anomalies = self.prediction_agent.detect_anomalies(energy_records)
                
                results['predictions'] = {
                    'forecasts_generated': len(forecasts),
                    'anomalies_detected': len(anomalies)
                }
                
                # Save predictions to database (robust to agent output variations)
                def _extract_forecast_field(forecast, *keys, default=None):
                    for k in keys:
                        if k in forecast:
                            return forecast[k]
                    return default

                for forecast in forecasts[:10]:  # Limit to avoid too many saves
                    # Accept multiple possible key names from prediction agent
                    region = _extract_forecast_field(forecast, 'region', 'region_name')
                    pred_date = _extract_forecast_field(forecast, 'date', 'predicted_date', 'predicted_date_ts')
                    pred_value = _extract_forecast_field(forecast, 'demand_mw', 'predicted_value', 'value')
                    conf_low = _extract_forecast_field(forecast, 'confidence_lower', 'ci_lower')
                    conf_high = _extract_forecast_field(forecast, 'confidence_upper', 'ci_upper')

                    # Coerce types where necessary
                    try:
                        # handle pandas Timestamp
                        if hasattr(pred_date, 'to_pydatetime'):
                            pred_date = pred_date.to_pydatetime()
                        # if numpy types
                        if hasattr(pred_value, 'item'):
                            pred_value = float(pred_value.item())
                        else:
                            pred_value = float(pred_value)
                    except Exception:
                        # fallback to skip saving invalid forecast
                        continue

                    repository.PredictionRepository.create_prediction(
                        db,
                        prediction_type='forecast',
                        region=region or 'unknown',
                        predicted_date=pred_date,
                        predicted_value=pred_value,
                        confidence_lower=float(conf_low) if conf_low is not None else None,
                        confidence_upper=float(conf_high) if conf_high is not None else None,
                        model_version='v1.0',
                        additional_metadata={}
                    )
            
            # Generate alerts if requested
            alerts_generated = 0
            if include_alerts:
                alerts = self.alert_agent.monitor_and_alert(
                    energy_records, outage_records,
                    anomalies if include_predictions else None
                )
                alerts_generated = len(alerts)
                
                # Save alerts to database (support agent Alert objects and dicts)
                for alert in alerts:
                    # support both agent Alert objects and dicts
                    if isinstance(alert, dict):
                        alert_type = alert.get('alert_type')
                        severity = alert.get('severity')
                        region = alert.get('region')
                        title = alert.get('title')
                        message = alert.get('message')
                        threshold_value = alert.get('threshold_value')
                        actual_value = alert.get('actual_value')
                        additional_metadata = alert.get('additional_metadata', alert.get('metadata'))
                    else:
                        alert_type = getattr(alert, 'alert_type', None)
                        severity = getattr(alert, 'severity', None)
                        region = getattr(alert, 'region', None)
                        title = getattr(alert, 'title', None)
                        message = getattr(alert, 'message', None)
                        threshold_value = getattr(alert, 'threshold_value', None)
                        actual_value = getattr(alert, 'actual_value', None)
                        # agent uses `metadata` attribute; repository expects `additional_metadata`
                        additional_metadata = getattr(alert, 'additional_metadata', None) or getattr(alert, 'metadata', None)

                    repository.AlertRepository.create_alert(
                        db,
                        alert_type=alert_type or 'unknown',
                        severity=severity or 'low',
                        title=title or 'Alert',
                        message=message or '',
                        region=region,
                        threshold_value=threshold_value,
                        actual_value=actual_value,
                        additional_metadata=additional_metadata
                    )
                
                results['alerts'] = {
                    'generated': alerts_generated
                }
            
            # Update analysis run
            execution_time = time.time() - start_time
            repository.AnalysisRunRepository.update_analysis_run(
                db, run.id,
                status='completed',
                records_processed=len(energy_records) + len(outage_records),
                peak_demand_mw=peak_analysis.peak_demand_mw,
                peak_region=peak_analysis.peak_region,
                total_outages=outage_analysis.total_outages,
                alerts_generated=alerts_generated,
                execution_time_seconds=execution_time,
                additional_metadata=results
            )
            
            results['run_id'] = run.id
            results['execution_time_seconds'] = execution_time
            
            return results
            
        except Exception as e:
            # Update run as failed
            repository.AnalysisRunRepository.update_analysis_run(
                db, run.id,
                status='failed',
                error_message=str(e)
            )
            raise
    
    # ========================================================================
    # Prediction Services
    # ========================================================================
    
    def generate_forecasts(
        self, 
        db: Session, 
        region: Optional[str] = None,
        forecast_days: int = 7
    ) -> List[Dict[str, Any]]:
        """
        Generate demand forecasts.
        
        Args:
            db: Database session
            region: Specific region or None for all
            forecast_days: Number of days to forecast
            
        Returns:
            List of forecast dictionaries
        """
        # Get historical data
        if region:
            energy_records_db = repository.EnergyRepository.get_by_region(db, region)
        else:
            energy_records_db = repository.EnergyRepository.get_all_energy_records(db)
        
        energy_records = [
            EnergyRecord(date=r.date, region=r.region, demand_mw=r.demand_mw)
            for r in energy_records_db
        ]
        
        # Generate forecasts
        forecasts = self.prediction_agent.forecast_demand(
            energy_records, forecast_days=forecast_days
        )
        
        return forecasts
    
    def detect_anomalies(
        self, 
        db: Session,
        contamination: float = 0.1
    ) -> List[Dict[str, Any]]:
        """
        Detect anomalies in energy data.
        
        Args:
            db: Database session
            contamination: Expected proportion of anomalies
            
        Returns:
            List of anomaly dictionaries
        """
        # Get data
        energy_records_db = repository.EnergyRepository.get_all_energy_records(db)
        energy_records = [
            EnergyRecord(date=r.date, region=r.region, demand_mw=r.demand_mw)
            for r in energy_records_db
        ]
        
        # Detect anomalies
        anomalies = self.prediction_agent.detect_anomalies(
            energy_records, contamination=contamination
        )
        
        return anomalies
    
    # ========================================================================
    # Alert Services
    # ========================================================================
    
    def get_alert_statistics(self, db: Session) -> Dict[str, Any]:
        """
        Get alert statistics.
        
        Args:
            db: Database session
            
        Returns:
            Alert statistics dictionary
        """
        all_alerts = repository.AlertRepository.get_all_alerts(db, limit=1000)
        active_alerts = repository.AlertRepository.get_active_alerts(db)
        
        # Calculate statistics
        by_severity = {}
        by_type = {}
        
        for alert in all_alerts:
            by_severity[alert.severity] = by_severity.get(alert.severity, 0) + 1
            by_type[alert.alert_type] = by_type.get(alert.alert_type, 0) + 1
        
        return {
            'total_alerts': len(all_alerts),
            'active_alerts': len(active_alerts),
            'resolved_alerts': len(all_alerts) - len(active_alerts),
            'by_severity': by_severity,
            'by_type': by_type
        }


# Global service instance
api_service = APIService()


def get_api_service() -> APIService:
    """Get API service instance."""
    return api_service
