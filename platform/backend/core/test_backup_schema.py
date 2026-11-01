from copy import deepcopy
from django.test import SimpleTestCase
from manufacturer_erp.backup_schema import comparable,literal_array_notation


class BackupSchemaNotationTests(SimpleTestCase):
    def test_exact_literal_cast_equivalence_in_partial_indexes_constraints_and_policies(self):
        source="(ARRAY['pending'::character varying, 'approved'::character varying])::text[]"
        restored="ARRAY[('pending'::character varying)::text, ('approved'::character varying)::text]"
        left={'tables':{'t':{'rows':1,'sha256':'original'}},'schema':{
            'constraints':[['t','check','CHECK (state = ANY ('+source+'))']],
            'indexes':[['t','partial','CREATE UNIQUE INDEX partial ON t(id) WHERE state = ANY ('+source+')']],
            'policies':[['t','read','PERMISSIVE',['public'],'SELECT','state = ANY ('+source+')',None]],
            'other':'unchanged'}}
        right=deepcopy(left)
        for kind in ['constraints','indexes']:right['schema'][kind][0][2]=right['schema'][kind][0][2].replace(source,restored)
        right['schema']['policies'][0][5]=right['schema']['policies'][0][5].replace(source,restored)
        original=deepcopy(left)
        self.assertEqual(comparable(left),comparable(right))
        self.assertEqual(left,original)
        for mutate in [lambda v:v['tables']['t'].update(sha256='changed'),
                lambda v:v['schema']['indexes'][0].__setitem__(2,'CREATE INDEX partial ON t(id)'),
                lambda v:v['schema']['policies'][0].__setitem__(4,'ALL'),
                lambda v:v['schema'].__setitem__('other','changed')]:
            changed=deepcopy(right);mutate(changed)
            self.assertNotEqual(comparable(left),comparable(changed))

    def test_nonliteral_arrays_other_casts_and_expressions_are_not_normalized(self):
        for sql in ["(ARRAY[state::character varying])::text[]", "(ARRAY['x'::varchar(5)])::text[]",
                "(ARRAY['x'::character varying, fn()])::text[]", "(ARRAY['x'::character varying])::integer[]"]:
            self.assertEqual(literal_array_notation(sql),sql)
        self.assertIsNone(literal_array_notation(None))
        self.assertEqual(literal_array_notation("(ARRAY['O''Brien'::character varying])::text[]"),
            "ARRAY[('O''Brien'::character varying)::text]")
