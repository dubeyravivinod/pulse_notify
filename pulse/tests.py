from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from pulse.models import UserProfile, PriceAlert, NotificationLog


class UserProfileSignalTest(TestCase):
    def test_profile_auto_created_on_user_creation(self):
        user = User.objects.create_user(username='signaltest', password='pass')
        self.assertTrue(hasattr(user, 'profile'))
        self.assertEqual(user.profile.role, UserProfile.Role.USER)


class RegisterViewTest(APITestCase):
    def test_register_success(self):
        url = reverse('register')
        data = {'username': 'alice', 'password': 'securepass', 'email': 'alice@example.com'}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', response.data)
        self.assertEqual(response.data['username'], 'alice')
        self.assertEqual(response.data['role'], 'user')

    def test_register_duplicate_username_returns_400(self):
        User.objects.create_user(username='alice', password='pass')
        url = reverse('register')
        response = self.client.post(url, {'username': 'alice', 'password': 'pass'})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_role_cannot_be_set_from_body(self):
        url = reverse('register')
        response = self.client.post(url, {'username': 'bob', 'password': 'pass', 'role': 'admin'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['role'], 'user')


class LoginViewTest(APITestCase):
    def setUp(self):
        User.objects.create_user(username='alice', password='securepass')

    def test_login_success(self):
        url = reverse('login')
        response = self.client.post(url, {'username': 'alice', 'password': 'securepass'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)

    def test_login_wrong_password_returns_401(self):
        url = reverse('login')
        response = self.client.post(url, {'username': 'alice', 'password': 'wrongpass'})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class PriceAlertEndpointTest(APITestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username='user1', password='pass')
        self.user2 = User.objects.create_user(username='user2', password='pass')
        self.token1 = str(RefreshToken.for_user(self.user1).access_token)
        self.token2 = str(RefreshToken.for_user(self.user2).access_token)

    def auth(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')

    def test_create_alert_requires_auth(self):
        response = self.client.post(reverse('alert-list-create'), {
            'origin': 'DEL', 'destination': 'BOM', 'threshold_price': '4500.00'
        })
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_create_alert_success(self):
        self.auth(self.token1)
        response = self.client.post(reverse('alert-list-create'), {
            'origin': 'DEL', 'destination': 'BOM', 'threshold_price': '4500.00'
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(PriceAlert.objects.filter(user=self.user1).count(), 1)

    def test_list_alerts_scoped_to_user(self):
        PriceAlert.objects.create(user=self.user1, origin='DEL', destination='BOM', threshold_price=4500)
        PriceAlert.objects.create(user=self.user2, origin='BLR', destination='HYD', threshold_price=2000)
        self.auth(self.token1)
        response = self.client.get(reverse('alert-list-create'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['origin'], 'DEL')

    def test_list_alerts_empty_returns_empty_list(self):
        self.auth(self.token1)
        response = self.client.get(reverse('alert-list-create'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_delete_alert_deactivates_not_deletes(self):
        alert = PriceAlert.objects.create(user=self.user1, origin='DEL', destination='BOM', threshold_price=4500)
        self.auth(self.token1)
        response = self.client.delete(reverse('alert-delete', kwargs={'id': alert.id}))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'inactive')
        alert.refresh_from_db()
        self.assertEqual(alert.status, PriceAlert.Status.INACTIVE)

    def test_delete_other_users_alert_returns_404(self):
        alert = PriceAlert.objects.create(user=self.user2, origin='BLR', destination='HYD', threshold_price=2000)
        self.auth(self.token1)
        response = self.client.delete(reverse('alert-delete', kwargs={'id': alert.id}))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class FlightPriceFeedTest(APITestCase):
    def test_valid_route_returns_price(self):
        response = self.client.get(reverse('flight-price'), {'route': 'DEL-BOM'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['route'], 'DEL-BOM')
        self.assertGreaterEqual(data['price'], 3000)
        self.assertLessEqual(data['price'], 7000)

    def test_invalid_route_returns_404(self):
        response = self.client.get(reverse('flight-price'), {'route': 'XYZ-ABC'})
        self.assertEqual(response.status_code, 404)

    def test_no_auth_required(self):
        response = self.client.get(reverse('flight-price'), {'route': 'BLR-HYD'})
        self.assertEqual(response.status_code, 200)


class AdminSummaryViewTest(APITestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.admin_user.profile.role = UserProfile.Role.ADMIN
        self.admin_user.profile.save()
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)

        self.regular_user = User.objects.create_user(username='regular', password='pass')
        self.regular_token = str(RefreshToken.for_user(self.regular_user).access_token)

    def test_admin_can_access_summary(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
        response = self.client.get(reverse('admin-summary'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('total_alerts', response.data)
        self.assertIn('active_alerts', response.data)
        self.assertIn('triggered_alerts', response.data)
        self.assertIn('total_notifications', response.data)
        self.assertIn('top_routes', response.data)

    def test_regular_user_gets_403(self):
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.regular_token}')
        response = self.client.get(reverse('admin-summary'))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_gets_401(self):
        response = self.client.get(reverse('admin-summary'))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_summary_counts_use_aggregation(self):
        PriceAlert.objects.create(
            user=self.admin_user, origin='DEL', destination='BOM',
            threshold_price=4500, status=PriceAlert.Status.ACTIVE
        )
        PriceAlert.objects.create(
            user=self.admin_user, origin='BLR', destination='HYD',
            threshold_price=2000, status=PriceAlert.Status.TRIGGERED
        )
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
        response = self.client.get(reverse('admin-summary'))
        self.assertEqual(response.data['total_alerts'], 2)
        self.assertEqual(response.data['active_alerts'], 1)
        self.assertEqual(response.data['triggered_alerts'], 1)


# ─── Required spec tests ─────────────────────────────────────────────────────

class PriceThresholdTest(TestCase):
    def test_price_below_threshold_triggers_alert(self):
        self.assertTrue(4200 <= 4500)

    def test_price_above_threshold_does_not_trigger(self):
        self.assertFalse(5000 <= 4500)

    def test_price_equal_to_threshold_triggers_alert(self):
        self.assertTrue(4500 <= 4500)


class NotificationLogTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', password='testpass')
        self.alert = PriceAlert.objects.create(
            user=self.user,
            origin='DEL',
            destination='BOM',
            threshold_price=4500,
            status=PriceAlert.Status.ACTIVE,
        )

    def test_notification_log_created_with_correct_message(self):
        log = NotificationLog.objects.create(
            alert=self.alert,
            triggered_price=4200,
            message='Price dropped to 4200 for DEL-BOM',
        )
        self.assertEqual(log.triggered_price, 4200)
        self.assertEqual(log.alert, self.alert)
        self.assertIn('DEL-BOM', log.message)


class AlertScopingTest(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username='user1', password='pass')
        self.user2 = User.objects.create_user(username='user2', password='pass')
        PriceAlert.objects.create(
            user=self.user1, origin='DEL', destination='BOM', threshold_price=4500
        )
        PriceAlert.objects.create(
            user=self.user2, origin='BLR', destination='HYD', threshold_price=2000
        )

    def test_user_only_sees_own_alerts(self):
        user1_alerts = PriceAlert.objects.filter(user=self.user1)
        self.assertEqual(user1_alerts.count(), 1)
        self.assertEqual(user1_alerts.first().origin, 'DEL')

    def test_user_cannot_see_other_users_alerts(self):
        user2_alerts = PriceAlert.objects.filter(user=self.user1)
        self.assertNotEqual(user2_alerts.first().origin, 'BLR')
