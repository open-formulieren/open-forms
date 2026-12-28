=============
Open Forms v3
=============

Changes for major version 3 of Open Forms.

.. warning::

   The versions listed here no longer receive bugfixes, they are end-of-life. For
   maintained versions, see :ref:`changelog`.

3.0.9 (2025-07-09)
==================

Final bugfix release in the ``3.0.x`` series.

* Fixed broken link.
* Updated backend dependencies:

    - Bumped django to 4.2.23.
    - Bumped requests to 2.32.4.
    - Bumped urllib3 to 2.5.0.
    - Bumped vcrpy to 7.0.0.

3.0.8 (2025-05-23)
==================

Regular bugfix release.

**Minor security improvements**

On request the low severity security patches from 3.1.0 are backported.

* Administrators are no-longer able to change the submission summary PDF through the
  admin interface.
* SVGs uploaded through the admin interface, used for logos and favicons, are now
  automatically sanitized.
* The form preview seen by form designers in the admin now applies extra HTML sanitation
  on the client side. The backend already properly escaped this and the public UI was
  never affected.

**Bugfixes**

* [:backend:`5289`] Fixed crash in fix-script.
* [:backend:`4933`] Fixed missing Cosign v2 information for registraton email templates.

**Project maintenance**

* Upgraded django to 4.2.21 with the latest security patches.

3.0.7 (2025-04-16)
==================

.. warning:: Manual intervention required

    In this bugfix release we fixed a bug regarding the default values of some components
    being ``null``. We added a script to fix any forms that still might be affected by these
    issues. You should run this script after deploying the patch release, to make sure the
    default values of affected components are fixed.

    .. code-block:: bash

        # in the container via ``docker exec`` or ``kubectl exec``:
        python /app/bin/fix_component_default_values.py

**Bugfixes**

* [:backend:`5214`] Fixed employee ID not being used in the authentication context when
  the organization-via-OIDC plugin is used.
* [:backend:`5238`] Fixed the order of form versions in version history.
* [:backend:`5181`] Fixed incorrect ``null`` default values in components.
* [:backend:`5239`] Fixed ``kvkNummer`` attribute not being sent in ZGW API's registration.
* [:backend:`5188`] Fixed wrong prefill fields/attributes being logged.
* [:backend:`5155`] Fixed ``initial_date_reference`` being lost on language change while
  filling out a form.
* [:backend:`4662`, :backend:`5147`] Fixed not-required selectboxes field preventing
  pausing the form.
* Fixed SAMLv2 metadata generation when multiple certificates are configured.
* Fixed the NLX directory URLs.
* [:backend:`5245`] Fixed broken variable mapping configuration when multiple registration
  backends are available on a form.

**Project maintenance**

* Fixed test flakiness.
* Updated backend dependencies:

    - Bumped zgw-consumers to 0.38.0
    - Bumped django-digid-eherkenning to 0.21.0

3.0.6 (2025-03-17)
==================

Regular bugfix release.

.. warning:: Manual intervention required

    In the 3.0.2 bugfix release we fixed a bug regarding Objects API registration not
    being shown in the variables tab, and in 3.0.6 we fixed a bug regarding the default
    values of radio fields being ``null``. In this bugfix we added scripts to fix any forms
    that still might be affected by these issues. You should run these scripts after
    deploying the patch release, to make sure all Objects API registrations are correctly
    configured, and the default values of radio fields are fixed.

    .. code-block:: bash

        # in the container via ``docker exec`` or ``kubectl exec``:
        python /app/bin/fix_objects_api_form_registration_variables_mapping.py
        python /app/bin/fix_radio_component_default_values.py

    Alternatively, you can also manually edit all the affected forms in the
    admin interface. For the Objects API, this would require you to remove the Objects API
    registrations, and re-define them. For the radio fields, this would require you to change
    the ``defaultValue`` of all radio components from ``null`` to an empty string ``""``.


**Bugfixes**

* [:backend:`5158`] Fixed not being able to delete ZGW API groups.
* [:backend:`5142`] Fixed logic tab crashing and incorrectly displaying 0 component
  variables when removing fields from the form.
* [:backend:`5124`] Fixed hidden prefill fields triggering validation.
* [:backend:`5031`] Fixed missing ``variables_mapping`` in the Objects API registration
  plugin.
* [:backend:`5104`] Fixed ``null`` default values for radio fields.

3.0.5 (2025-03-03)
==================

Regular bugfix release.

.. warning:: Manual intervention required

    We fixed a bug that would mess with the validation of the soft-required components.
    A script is included to fix the forms that are affected - you need to run this
    after deploying the patch release.

    .. code-block:: bash

        # in the container via ``docker exec`` or ``kubectl exec``:
        python /app/bin/fix_softrequired_component_required_validation.py

    Alternatively, you can also manually edit all the affected forms in the
    admin interface. Simply edit the soft-required components by opening the ``JSON`` view
    and within the ``validate`` key change ``required: true`` to ``required: false``.

**Bugfixes**

* [:backend:`5086`, :backend:`5090`] Fixed soft-required errors being shown for hidden
  upload fields and blocking going to the next form step.
* [:backend:`5039`] Fixed some error messages not shown properly in the Email
  Registration plugin.
* Worked around some performance issues while evaluating form logic.
* [:backend:`5089`] Fixed service fetch configuration automatically changing from
  snake-case to camel-case.

3.0.4 (2025-02-06)
==================

Hotfix release for performance problems in the admin.

* [:backend:`5084`] Fixed the performance issues when saving form steps/definitions with
  large numbers of components (30-100), especially if they are reusable form definitions
  used in many (20+) forms. This was caused by an earlier patch for :backend:`5058`.

3.0.3 (2025-02-05)
==================

Bugfix release on request.

* [:backend:`4375`] Reverted "Removed environment variable
  ``DISABLE_SENDING_HIDDEN_FIELDS`` for Objects API."

3.0.2 (2025-01-31)
==================

Regular bugfix release.

* [:backend:`4689`] Fixed file uploads in repeating groups not being processed correctly.
* [:backend:`5034`] Fixed Objects API registration plugin crashing when
  "update existing object" is not enabled.
* [:backend:`5035`] Fixed duplicate values being sent by legacy Objects API registration
  plugin.
* [:backend:`5058`] Fixed race conditions and database errors being caused when editing
  forms, originally because of :backend:`4900`.
* [:backend:`5021`] Fixed Objects API registration plugin not being shown in the
  variables tab when it has just been added.

3.0.1 (2025-01-10)
==================

Hotfix release addressing a potential upgrade issue.

* Fixed an upgrade check not blocking the database migrations from starting.

3.0.0 "Heerlijkheid" (2025-01-09)
=================================

Open Forms 3.0.0 is a feature release.

.. epigraph::

   Until the 19th century, the countryside of North and South Holland was divided into
   hundreds of small legal-administrative units, the 'lordships' (Heerlijkheid). The current
   municipalities can be considered as a kind of successors of the former lordships. The release
   name reflects the influence of various large and smaller municipalities on this release.
   This is also a "lordly" release with many features, improvements and clean-ups.

This contains the changes from the alpha and fixes applied until the stable version.
BEFORE upgrading to 3.0.0, please read the release notes carefully and review the instructions
in the documentation under **Installation** > **Upgrade details to Open Forms 3.0.0**.

Upgrade procedure
-----------------
Open Forms 3.0 is a major version and contains a number of breaking changes. We've done a lot of
internal cleanups and removed old and deprecated features. Of course we were mindful in removing
only obsolete/unused features and we expect the impact to be minor.

To upgrade to 3.0, please:

* ⚠️ Ensure you upgrade to Open Forms 2.8.2 before upgrading to the 3.0 release series.

* ⚠️ Please review the instructions in the documentation under **Installation** >
  **Upgrade details to Open Forms 3.0.0** before and during upgrading. You can find
  details for the deprecated code and how this might affect you.

Where possible, we have included upgrade checks that can you inform about detected problems before
any database changes are made. We will add (some) of these checks to the next 2.8.x patch release
to so you can run them to explore possible impact.

Major features
--------------

**📥 Objects API Prefill (a.k.a. product prefill)**

If you store information about requests/products for users in the Objects API, you can now use this data
to populate a form. For example to request or renew the product (object) again. Bits of information from the referenced
record are prefilled into form fields and variables.

Additionally, you can opt to update the existing object rather than create a new one during registration!

An example is defined in :ref:`Prefill examples <examples_objects_prefill>`.

**🖋️ Cosign flow improvements**

We now provide a much more intuitive user experience to have someone cosign a form submission - users need
to click less and in general we removed a lot of friction for this process.

On top of that, the new configuration options for cosign allow you to tweak the content of emails and screens
when cosigning is enabled in a form - from inviting someone to cosign to the confirmation page they get.

**💳 More powerful price calculations**

We made it simpler and more intuitive for form designers to define dynamic price logic rules - these are now
part of the regular logic rules. This also enables you to perform more complex calculations and interact with
external systems to retrieve pricing information!

**🛑 Limiting the amount of submissions**

You can now specify a maximum number of submissions for a given form, useful for limited availability/capacity
situations, such as raffles or sign-ups to events. Related to that, we expanded the statistics to allow exporting
the successfully registered submissions.

**🤖 Automatic technical configuration**

We're shipping some tooling for infrastructure teams that deploy Open Forms - this makes it possible to
provision some configuration aspects that previously had to be done in the admin interface via point-and-click.

We're still expanding on the covered configuration aspects, so stay tuned for more!

**🚸 User Experience improvements**

We have made a ton of user experience improvements in registration and prefill plugin configurations! No
more copying of URLs from other systems - instead, you select the relevant option in a dropdown.
Dropdowns that support a search field to wade through those tens or hundreds of available case types!

And, wherever you need to choose a form variable, you now have the options grouped by type of variable
*and* the context of where this variable occurs, topped of with a search field.

Detailed changes
----------------

**Breaking changes**

* [:backend:`4375`] Removed environment variable ``DISABLE_SENDING_HIDDEN_FIELDS`` for
  Objects API.
* Removed automatic patching for ``cosign_information`` template tag.
* [:backend:`3283`] Removed deprecated code (please review the instructions in the documentation
  under **Installation** > **Upgrade details to Open Forms 3.0.0** for all the necessary details):

    - ``registration_backend`` and ``registration_backend_options`` fields from form.
    - Old API location url.
    - Conversion of ``stuf-zds-create-zaak:ext-utrecht`` to ``stuf-zds-create-zaak`` during import.
    - Objecttype URL to UUID import conversion.
    - Backwards compatible styling.
    - Password Formio component.
    - Legacy formio translation converter.
    - Deprecated/disabled legacy OIDC callback endpoints by default.
    - Documented registration backend migration procedure.
    - Made Objects API and ZGW APIs group fields non-nullable where this is necessary.
    - Normalized API endpoints to use kebab-case instead of snake-case.
    - Removed unnecessary filter behaviour on form definitions endpoint.
    - Removed legacy machtigen context.
    - Removed old appointments flow and refactored code according to the new one.
    - Made submission in temporary file uploads non-nullable.
    - Removed conversion of form step URL to form step UUID.
    - Made form definition name read only.
* [:backend:`4771`] Removed price logic rules in favour of normal logic rules.

**New features**

* [:backend:`4969`] Improved the UX of the form designer:

    - The base form configuration tab now groups related fields and collapses them to declutter the UI.
    - Moved the introduction page configuration to clarify the difference with the introduction text fields.
* Registration plugins:

    * [:backend:`4686`] All the registration plugin configuration options are now consistently managed in a
      modal with better UX.

    * Email:

        * [:backend:`4650`] The email registration plugin now allows setting the recipient using form variables.
    * Objects API:

        * [:backend:`4978`] The "variables mapping" configuration is now the default - this does not affect existing
          forms.
        * Updated technical configuration documentation for Objects API.
        * [:backend:`4398`] You can now update a referenced existing object rather than create a new record.
          When the object is being updated, the BSN of the authenticated user is verified against the existing
          object data.
        * [:backend:`4418`] You can now map individual parts of the addressNL component.
    * ZGW APIs:

        * [:backend:`4606`] Improved the user experience of the plugin:

          - All dropdowns/comboboxes now have a search field.
          - You can now select which catalogue to use, which enables you to select the case and
            document types in dropdowns that show only relevant options.
          - During registration the plugin will now automatically select the right version of a case and
            document type.
          - The URL-based configuration can still be used, but it's deprecated and will be removed in the
            future.
        * [:backend:`4796`] You can now select a product to be set on the created case from the selected case
          type in the ZGW APIs registration plugin.
        * [:backend:`4344`] You can now select which Objects API group to use rather than "the first one"
          being used always.
    * StUF-ZDS:

        * [:backend:`4319`] You can now provide a custom document title for StUF-ZDS via the component
          configuration.
        * [:backend:`4762`] The cosigner identifier (BSN) is now included in the created case.
* Prefill plugins:

    * Added documentation for product prefill in user manual.

    * Objects API:

        * [:backend:`4396`, :backend:`4693`, :backend:`4608`, :backend:`4859`] You can now configure a variable
          to be prefilled from the Objects API (a.k.a. "product prefill"):

          - It's possible to assign individual properties from the object type to particular form variables.
          - To avoid duplicating configuration, you can copy the configuration from a configured registration
            backend.

* Payment plugins:

    * Ogone:

        * [:backend:`3457`] Custom ``title`` and ``com`` parameters can now be defined in Ogone payment plugin.
* [:backend:`4785`] Updated the eHerkenning metadata generation to match the latest standard version(s).
* [:backend:`4930`] It's now possible to export registered submission metadata via the form statistics
  admin page. This can be based on specific date range.
* The documentation of Open Forms is now available for offline access too. You can find a PDF link
  on the bottom of the page.
* [:backend:`2173`] The map component now supports using a different background/tile layer.
* [:backend:`4321`] Forms can now have a submission limit. The SDK displays appropriate messages when
  this limit is reached.
* [:backend:`4895`] Added metadata to the outgoing confirmation and cosign request emails.
* [:backend:`4789`, :backend:`4788`, :backend:`4787`] Added ``django-setup-configuration`` to programmatically
  configure Open Forms' connection details to the Objects and ZGW APIs. You can load a confguration file via
  the ``setup_configuration`` management command. Additional information/instructions are provided in
  :ref:`installation_configuration_cli`.
* [:backend:`4798`] Made the confirmation box consistent with other modals and improved the UX.
* [:backend:`4320`] Improved the cosign flow and the texts used in cosign flows, while adding more
  flexibility:

    - You can now use templates specifically for cosigning for the confirmation screen content,
      with the ability to include a 'cosign now' button.
    - You can now use templates specifically for cosigning for the confirmation email subject and content.
    - When links are used in the cosign request email, the cosigner can now directly click through without
      having to enter a code to retrieve the submission.
    - Updated the default templates with better text/instructions.
    - Updated translations of improved texts.
* [:backend:`4815`] The minimum submission removal limit is now 0 days, allowing submissions to be deleted on the
  same day they were created.
* [:backend:`4717`] Improved accessibility for site logo, error message element and PDF documents.
* [:backend:`4719`] Improved accessibility in postcode fields.
* [:backend:`4707`] You can now resize the Json Logic widgets.
* [:backend:`4720`] Improved accessibility for the skiplink and the PDF report.
* [:backend:`4764`] Added the ability to set the submission price calculation to variable.
* [:backend:`4716`] Added translations for form fields and associated error messages improvements.
* [:backend:`4524`, :backend:`4675`] Selecting a form variable is now more user friendly. Variables
  are logically grouped and a search box was added.
* [:backend:`4709`] Improved the error feedback if unexpected errors happening during form saving
  in the form designer.

**Bugfixes**

* [:backend:`4978`] Fixed accidental HTML escaping in summary PDF/confirmation email and marking a
  variable as a geometry one.
* Fixed help texts in Objects API prefill.
* [:backend:`4579`] Fixed wrong steps being blocked when logic uses the "trigger from step" option.
* [:backend:`4900`] Fixed submission value variables recoupling for reusable form definitions.
* [:backend:`4795`] Fixed not always being able to upload ``.msg`` and ``.zip`` files.
* [:backend:`4825`] Log prefill failures only for the relevant authentication flow applied in a form.
* [:backend:`4863`] Fixed a crash when organisation login is used for a form.
* [:backend:`4955`] Fixed wrong lat/long coordinates order being used in Objects API and ZGW APIs
  registration.
* [:backend:`4821`] Fixed the email digest incorrectly reporting BRK/addressNL configuration issues.
* [:backend:`4949`] Fixed Modal's close button on dark mode.
* [:backend:`4886`] Fixed certain variants of CSV files not passing validation on Windows.
* [:backend:`4832`] Fixed certain object type properties not being available in the registration variable
  mapping.
* [:backend:`4853`, :backend:`4899`] Fixed empty optional configuration fields not passing validation
  in multiple registration backends.
  backends.
* [:backend:`4884`] Ensured that no form variables are created for soft required errors
  component.
* [:backend:`4874`] Fixed Dockerfile concerning missing scripts.
* [:backend:`3901`] Fixed cosign state not taking the logic/dynamic behaviour of cosign
  component into account.
* [:backend:`4824`] Ensured that the FormVariables are in line with the state of the
  FormDefinitions after saving.
* Fixed Django admin form field markup after Django v4.2.
* Fixed long words taking a lot of place and pushing icons.
* Fixed markup of checkboxes with help text.
* Fixed migration for update summary tag.
* [:backend:`4320`] Fixed ambiguous langugage in the summary PDF when the submission
  still requires cosigning.
* Fixed variables mapping by applying fallback for missing form values.
* [:backend:`4862`] Fixed unintended hashing of identifying attributes when the cosigner
  logs out.
* [:backend:`4732`] Fixed CSP issues for Expoints and Govmetric analytics.
* Fixed examples in the documentation for logic with date and duration calculations.
* [:backend:`4745`] Fixed missing registration variable to the Objects API with all
  the attachment URLs.
* [:backend:`4823`] Fixed uploaded files with leading or trailing whitespaces in the
  filename.
* [:backend:`4810`] Fixed uppercase component variable values turing lowercase.
* [:backend:`4772`] Fixed select components with integer values being treated as numbers
  instead of strings.
* [:backend:`4727`] Fixed crash when a user defined variable was changed to an array
  datatype.
* Fixed type error in the preset nested validate schema for components.
* [:backend:`4802`] Fixed some dropdowns taking up more horizontal space than intended.
* [:backend:`4763`] Fixed temporary file uploads not being delete-able in the admin interface.
* [:backend:`4726`] Fixed the styling for form delete buttons.
* [:backend:`4744`] Fixed a performance regression in the logic check calls and general
  submission processing.
* [:backend:`4774`] Fixed ``textfield`` data not being converted to a string when numeric
  data is received from a prefill plugin.
* Fixed docs concerning invalid SSL certs and broken links.
* [:backend:`4765`] Fixed bug in components migration converter when multiple is True.
* [:backend:`4546`] Fixed the soft-required validation errors being shown in the summary PDF.
* Fixed validation error when saving a new form definition via the admin.
* [:backend:`4659`] Fixed ``null`` default values for text-based fields.
* [:backend:`4528`] Fixed vague error/log out situation when logging in with OIDC.
* [:backend:`3629`] Fixed submission bulk export crashing when the form has repeating
  groups.
* [:backend:`3705`] Updated timestamps in str representations.
* [:backend:`4713`] Fixed pre-request hook not running for all "Haal Centraal BRP
  Personen bevragen" operations (fixes Token Exchange extension).
* [:backend:`4600`] Fixed not all the content on the page getting translated after changing
  the form language.
* [:backend:`4733`] Fixed a segmentation fault that could occur in dev environments.
* [:backend:`4628`] Fixed a crash when copying a form with a "block next step" logic.
* [:backend:`4711`] Fixed broken submission form row styling.
* [:backend:`4695`] Fixed a performance issue during legacy Objects API registration
  plugin validation.
* [:backend:`4652`] Fixed misaligned validation errors in the form designer UI.
* [:backend:`4658`] Fixed certain variants of ZIP files not passing validation on Windows.
* [:backend:`4656`] Fixed a crash during validation when you have file upload components
  inside repeating groups.

**Project maintenance**

* Updated documentation concerning frontend toolchains and formio search strategies.
* [:backend:`4907`] Improved developer installation documentation.
* Improved the Storybook setup to be closer to the actual Django admin usage.
* [:backend:`4920`] Cleaned up and squashed migrations where this was possible.
* De-duplicated Open Forms version upgrade path checks.
* Documented expired domains for VCR testing.
* Reduced flakiness in test suite.
* [:backend:`3457`] Extended type checking to most of the payments app.
* Removed migration tests which relied on real models.
* Addressed warnings in DMN components.
* Removed duplicated MS Graph stories/plugin options.
* Removed unused ``uiSchema`` property from registration fields.
* Deleted obsoleted `.admin-fieldset` styling.
* Removed the custom helptext-as-tooltip styling and applied the default styling of Django.
* Replaced ``summary`` tag implementation with ``confirmation_summary``.
* Refactored/updated variables editor stories.
* [:backend:`4398`] Refactored the ``TargetPathSelect`` component.
* [:backend:`4849`] Updated prepare release template with missing VCR paths.
* Updated API endpoints concerning the language (NL -> En).
* [:backend:`4431`] Improved addressNL mapping backwards compatibility and refactored ObjectsAPI v2
  handler.
* Fixed recursion issues in component search strategies.
* Replaced duplicated code for payment/registration plugin configuration option forms, by adding a
  generic component.
* Now, we use explicit React config form for MS Graph registration options.
* Refactored demo plugins configuration to use modal.
* Cleaned up CI workflow.
* Removed 2.6.x from supported versions in Docker Hub description.
* Added 2.8.x to Docker Hub description.
* [:backend:`4721`] Updated the screenshots in the documentation for prefill and the
  Objects API manual.
* Moved 2.5 to unsupported versions in developer docs and documented 2.5.x EOL status.
* Updated frontend dependencies

    - Upgraded to MSW 2.x.
    - Dropped RJSF.
    - Storybook 8.3.5.
* Updated backend dependencies

    - Bumped Jinja2 to 3.1.5.
    - Bumped Django to 4.2.17 patch release.
    - Bumped tornado version.
    - Bumped lxml html cleaner.
    - Bumped waitress.
    - Bumped django-silk version to be compatible with Python 3.12.
    - Updated trivy-action to 0.24.0.

3.0.0-alpha.1 (2024-11-28)
==========================

This is an alpha release, meaning it is not finished yet or suitable for production use.

Detailed changes
----------------

**New features**

* [:backend:`4606`] Improved the user experience of the ZGW APIs registration plugin:

    - All dropdowns/comboboxes now have a search field.
    - You can now select which catalogue to use, which enables you to select the case and
      document types in dropdowns that show only relevant options.
    - During registration the plugin will now automatically select the right version of a case and
      document type.
    - The URL-based configuration can still be used, but it's deprecated and will be removed in the
      future.
* [:backend:`4418`] You can now map individual parts of the addressNL component in the Objects API
  registration plugin.
* [:backend:`4396`, :backend:`4693`] You can now configure a variable to be prefilled from the Objects API
  (a.k.a. "product prefill"):

    - It's possible to assign individual properties from the object type to particular form variables.
    - To avoid duplicating configuration, you can copy the configuration from a configured registration
      backend.
* [:backend:`4796`] You can now select a product to be set on the created case from the selected case type
  in the ZGW APIs registration plugin.
* [:backend:`4762`] The cosigner identifier (BSN) is now included in the created case in the StUF-ZDS
  registration plugin.
* [:backend:`4798`] Made the confirmation box consistent with other modals and improved the UX.
* [:backend:`4344`] You can now select which Objects API group to use in the ZGW APIs registration plugin
  rather than "the first one" being used always.
* [:backend:`4320`] Improved the cosign flow and the texts used in cosign flows, while adding more flexibility:

    - You can now use templates specifically for cosigning for the confirmation screen content,
      with the ability to include a 'cosign now' button.
    - You can now use templates specifically for cosigning for the confirmation email subject and content.
    - When links are used in the cosign request email, the cosigner can now directly click through without
      having to enter a code to retrieve the submission.
    - Updated the default templates with better text/instructions.
* [:backend:`4815`] Changed submission removal limit to 0, allowing submissions to be deleted after 0 days
  (i.e. on the same day).
* [:backend:`4717`] Improved accessibility for site logo, error message element and PDF documents.
* [:backend:`4707`] You can now resize the Json Logic widgets.
* [:backend:`4686`} All the registration plugin configuration options are now consistently managed in a
  modal with better UX.
* [:backend:`4720`] Improved accessibility for the skiplink and the PDF report.
* [:backend:`4719`] Improved accessibility in postcode fields.

**Bugfixes**

* [:backend:`4732`] Fixed CSP issues for Expoints and Govmetric analytics.
* Fixed examples in the documentation for logic with date and duration calculations.
* [:backend:`4745`] Fixed missing registration variable to the Objects API with all
  the attachment URLs.
* [:backend:`4810`] Fixed uppercase component variable values turing lowercase.
* [:backend:`4823`] Fixed uploaded files with leading or trailing whitespaces in the
  filename.
* [:backend:`4826`] Added a workaround for translatable defaults in database migrations.
* [:backend:`4772`] Fixed select components with integer values being treated as numbers
  instead of strings.
* [:backend:`4727`] Fixed crash when a user defined variable was changed to an array
  datatype.
* [:backend:`4802`] Fixed some dropdowns taking up more horizontal space than intended.
* Fixed some pre-configured component configurations not being applied entirely when adding them to the form.
* [:backend:`4763`] Fixed temporary file uploads not being delete-able in the admin interface.
* [:backend:`4726`] Fixed the styling for form delete buttons.
* [:backend:`4546`] Fixed the soft-required validation errors being shown in the summary PDF.

**Project maintenance**

* Upgraded to MSW 2.x.
* Bumped formio-builder version.
* [:backend:`3283`] Removed password Formio component.
* Upgraded some dependencies to their latest security releases.
* Dropped RJSF dependency.
* Bumped waitress.
* Replaced duplicated code for payment/registration plugin configuration option forms, by adding a generic
  component.
* Fixed recursion issues in component search strategies.

3.0.0-alpha.0 (2024-10-25)
==========================

This is an alpha release, meaning it is not finished yet or suitable for production use.

Detailed changes
----------------

**Breaking changes**

* [:backend:`4375`] Removed environment variable ``DISABLE_SENDING_HIDDEN_FIELDS`` for
  Objects API.

**New features**

* [:backend:`4546`] Added configuration options for soft-required validation of (file upload)
  fields to the form designer.
* [:backend:`4709`] Improved the error feedback if unexpected errors happening during form
  saving in the form designer.
* [:backend:`4524`, :backend:`4675`] Selecting a form variable is now more user friendly.
  Variables are logically grouped and a search box was added.
* [:backend:`4764`] You can now use a form variable as the source of the submission price
  to be paid.

**Bugfixes**

* [:backend:`3705`] Ensure timestamps are consistently displayed in the correct timezone
  in the admin interface.
* [:backend:`4600`] Fixed not all the content on the page getting translated after changing
  the form language.
* [:backend:`4659`] Fixed ``null`` default values for text-based fields.
* [:backend:`4733`] Fixed a segmentation fault that could occur in dev environments.
* [:backend:`4711`] Fixed broken submission form row styling.
* [:backend:`4695`] Fixed performance regression in Objects API (legacy) validation.
* [:backend:`4628`] Fixed a crash when copying a form with a "block next step" logic
  action.
* [:backend:`4713`] Fixed pre-request hook not running for all "Haal Centraal BRP
  Personen bevragen" operations (fixes Token Exchange extension).
* [:backend:`3629`] Fixed submission bulk export crashing when the form has repeating
  groups.

* [:backend:`4528`] Fixed vague error/log out situation when logging in with OIDC.
* [:backend:`4744`] Fixed a performance regression in the logic check calls and general
  submission processing.
* [:backend:`4774`] Fixed ``textfield`` data not being converted to a string when
  numeric data is received from a prefill plugin.

**Project maintenance**

* Updated Trivy image scanning CI pipeline.
* [:backend:`4588`] Reduced code duplication in payment related code.
* [:backend:`4721`] Updated the screenshots in the documentation for prefill and the
  Objects API manual.
