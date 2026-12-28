"""Check source categories for a specified question. Never add missing citations."""
from candidate import names, present, require


def check_roles(citations, inventory, required):
    """The custodian provides roles and their applicability independently of the answer."""
    require(isinstance(inventory,dict) and inventory and
            all(present(k) and present(v) for k,v in inventory.items()),'source roles')
    require(names(required) and set(required)<=set(inventory.values()),'required roles')
    require(names(citations,allow_empty=True),'citations')
    unregistered = sorted(set(citations)-inventory.keys())
    missing = sorted(set(required)-{inventory[k] for k in citations if k in inventory})
    return dict(status='HOLD' if missing or unregistered else 'ROLES_PRESENT',
                missing_roles=missing, unregistered=unregistered, engineering_release=False)
