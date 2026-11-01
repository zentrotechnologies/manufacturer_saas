from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from core.models import Membership
from core.testing import licensed_manufacturer
from People.models import Profile


class HeaderContextTests(TestCase):
    def test_name_and_designation_are_scoped_to_the_current_users_memberships(self):
        first=licensed_manufacturer(name='Header One',slug='header-one',industry='Assembly')
        second=licensed_manufacturer(name='Header Two',slug='header-two',industry='Assembly')
        user=get_user_model().objects.create_user(username='header-user',first_name='Header',last_name='Person')
        other=get_user_model().objects.create_user(username='header-other')
        member=Membership.objects.create(user=user,manufacturer=first,role='employee')
        foreign=Membership.objects.create(user=other,manufacturer=second,role='employee')
        Profile.objects.update_or_create(membership=member,defaults={'manufacturer':first,'designation':'Production planner'})
        Profile.objects.update_or_create(membership=foreign,defaults={'manufacturer':second,'designation':'Private foreign designation'})
        api=APIClient();api.force_authenticate(user)
        result=api.get('/api/workspace/context/')
        self.assertEqual(result.status_code,200)
        data=result.json()['data']
        self.assertEqual(data['display_name'],'Header Person')
        self.assertEqual(len(data['memberships']),1)
        self.assertEqual(data['memberships'][0]['designation'],'Production planner')
        self.assertNotIn('Private foreign designation',result.content.decode())
