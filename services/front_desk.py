from models.user_memory import ClinicUser

# Alert the front desk about an urgent matter.
def alert_front_desk(clinic_user: ClinicUser, reason: str) -> None:
    profile = clinic_user.profile
    print(
        f"[front desk] URGENT: {profile.get('full_name') or 'Unknown patient'} "
        f"(id={profile.get('id')}): {reason}"
    )
