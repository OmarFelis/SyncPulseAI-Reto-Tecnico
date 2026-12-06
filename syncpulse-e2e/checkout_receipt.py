from starlette.responses import Response


def public_checkout(request):
    if request.checkout_audit_receipt is None:
        return Response(status_code=422)
    return Response(status_code=201)
