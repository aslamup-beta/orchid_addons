# -*- coding: utf-8 -*-
{
    'name': 'Beta Hide Menu For User',
    'version': '8.0.1.0.1',
    'category': 'Tools',
    'summary': 'Hide specific menus for specific users',
    'description': """
Hide Menu For User
==================

Adds the screen Settings > Users > Hide Menus. Every menu selected there for a
user, and all of its sub-menus, disappears for that user only.

* Go to Settings > Users > Hide Menus and open a user.
* Click Edit and add menus to the "Hidden Menus" list.
* Save, then ask the user to reload the page.

The main administrator (user ID 1) always sees every menu, so it is not
possible to lock yourself out.

Hiding a menu does not remove access to its data. Use access controls and
record rules for that.
""",
    'author': 'Beta',
    'depends': ['base'],
    'data': [
        'views/res_users_view.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
