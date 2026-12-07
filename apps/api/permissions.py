from rest_framework.permissions import BasePermission


class HasRole(BasePermission):
    """Usage: permission_classes = [HasRole.of("LEGAL_OFFICER")]"""

    roles: set = set()

    @classmethod
    def of(cls, *roles):
        return type(f"HasRole_{'_'.join(roles)}", (cls,), {"roles": set(roles)})

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated
                    and request.user.approved_role_codes() & self.roles)
