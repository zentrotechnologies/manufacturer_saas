"""Canonicalize only PostgreSQL's equivalent literal varchar-array cast notation."""
import json
import re

ARRAY_CAST=re.compile(r"\(ARRAY\[((?:'(?:''|[^'])*'::character varying)(?:,\s*'(?:''|[^'])*'::character varying)*)\]\)::text\[\]")


def literal_array_notation(value):
    if value is None:return value
    def expanded(match):
        literals=re.findall(r"'(?:''|[^'])*'::character varying",match.group(1))
        return 'ARRAY['+', '.join('('+literal+')::text' for literal in literals)+']'
    return ARRAY_CAST.sub(expanded,value)


def comparable(inventory_value):
    # Compare every row digest, identity, security object and all other SQL exactly.
    value=json.loads(json.dumps(inventory_value,default=str))
    for kind in ['constraints','indexes']:
        for row in value['schema'][kind]:row[2]=literal_array_notation(row[2])
    for policy in value['schema']['policies']:
        policy[5]=literal_array_notation(policy[5]);policy[6]=literal_array_notation(policy[6])
    return value
