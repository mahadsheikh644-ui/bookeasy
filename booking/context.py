from booking.models import Business


def business(request):
    return {"business": Business.get()}
