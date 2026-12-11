"""Locust load test for Aegis Multi-Specialty Hospital API & Patient Chat."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from locust import HttpUser, between, task


class PatientTrafficUser(HttpUser):
    """Simulates concurrent hospital portal visitors browsing slots & chatting."""

    wait_time = between(1.0, 3.0)

    def on_start(self) -> None:
        self.session_id = f"locust-{uuid.uuid4().hex[:12]}"
        self.sample_date = (datetime.now().date() + timedelta(days=3)).isoformat()

    @task(3)
    def check_health(self) -> None:
        self.client.get("/api/health", name="/api/health")

    @task(2)
    def check_system_status(self) -> None:
        self.client.get("/api/system/status", name="/api/system/status")

    @task(2)
    def check_doctor_slots(self) -> None:
        self.client.get(
            "/api/appointments/slots",
            params={
                "doctor_name": "Dr. Ananya Sharma, DM",
                "appointment_date": self.sample_date,
            },
            name="/api/appointments/slots",
        )

    @task(2)
    def chat_greeting_and_hours(self) -> None:
        self.client.post(
            "/api/chat",
            json={
                "session_id": self.session_id,
                "message": "What are the hospital visiting hours?",
            },
            name="/api/chat [ops]",
        )

    @task(1)
    def chat_symptom_intake(self) -> None:
        self.client.post(
            "/api/chat",
            json={
                "session_id": f"locust-sym-{uuid.uuid4().hex[:8]}",
                "message": "I have a mild fever and body ache since yesterday.",
            },
            name="/api/chat [intake]",
        )
