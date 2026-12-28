.. _developers_responsive_theming:

==================
Responsive theming
==================

For its UI, Open Forms uses `NL Design System` (community) components and development
principles. It allows us to write "white label" code without a particular theme in mind,
and organizations are encouraged to define/bring their own theme.

Theming is typically done through the definition of design tokens. See
:ref:`configuration_general_styling_themes` for how to configure this in Open Forms.

Responsiveness
==============

Open Forms supports two viewport sizes:

* mobile
* desktop

The breakpoint for the mobile viewport is set at ``768px``, i.e. any viewport wider than
``767px`` is a "desktop".

Use the following media queries to target the viewports:

.. code-block:: css

    @media screen and (max-width: 767px) {
      /* mobile styles */
    }

    @media screen and (min-width: 768px) {
      /* desktop styles */
    }

Page scaffolding
----------------

The backend bundles the SDK and its styles, and has its own styling pipeline. Currently
it also identifies tablet and laptop breakpoints (until ``992px`` and ``1200px``
viewport widths respectively). These breakpoints will be simplified to just the mobile
and desktop variants.

.. deprecated:: 4.1

    Deprecated the tablet / laptop viewport breakpoints. They will be removed in Open
    Forms 5.0.

Design tokens and responsive styling
====================================

Open Forms applies NL Design System's recommended system for responsive theming: use one
set of design tokens and override their values on different viewports.

For example, to adapt the card component padding, you define the default token and set
up a mobile-specific override:

.. code-block:: css

    /* Code emitted by your design tokens build for your theme */
    .my-theme {
      --of-card-padding-block-end: 40px;
      --of-card-padding-block-start: 40px;
      --of-card-padding-inline-end: 40px;
      --of-card-padding-inline-start: 40px;
    }

    /* Mobile-specific overrides */
    @media screen and (max-width: 767px) {
      .my-theme {
        --of-card-padding-block-end: 20px;
        --of-card-padding-block-start: 20px;
        --of-card-padding-inline-end: 10px;
        --of-card-padding-inline-start: 10px;
      }
    }

As you can see, the same design tokens are used but they get assigned different values.

.. warning:: Before Open Forms 4.1, a number of viewport-specific tokens existed. These
   are deprecated as of Open Forms 4.1. See
   `Storybook > Developers > Upgrade Notes > 4.1.0 <https://open-formulieren.github.io/open-forms-sdk/>`_
   for the migration path.

Candidate tokens for responsive styling
=======================================

Below you find an (incomplete) list of tokens that you'll likely want to adapt depending
on the viewport.

Typography
----------

.. code-block:: none

    --utrecht-heading-1-font-size
    --utrecht-heading-1-line-height
    --utrecht-heading-2-font-size
    --utrecht-heading-2-line-height
    --utrecht-heading-3-font-size
    --utrecht-heading-3-line-height
    --utrecht-heading-4-font-size
    --utrecht-heading-4-line-height
    --utrecht-heading-5-font-size
    --utrecht-heading-5-line-height
    --utrecht-heading-6-font-size
    --utrecht-heading-6-line-height

Spacing / layout
----------------

.. code-block:: none

    --of-app-body-padding-block-start
    --of-app-grid-column-gap
    --of-app-grid-row-gap
    --of-app-padding-block-end
    --of-app-padding-block-start
    --of-app-padding-inline-end
    --of-app-padding-inline-start

    --of-app-progress-indicator-margin-inline-end
    --of-app-progress-indicator-margin-inline-start
    --of-app-language-switcher-padding-block-end
    --of-app-language-switcher-padding-block-start

    --of-modal-padding-block-end
    --of-modal-padding-block-start
    --of-modal-padding-inline-end
    --of-modal-padding-inline-start
    --of-modal-header-margin-inline-end
    --of-modal-sheet-inline-size

    --of-help-callout-page-dialog-align-items
    --of-help-callout-page-dialog-flex-direction
    --of-help-callout-page-dialog-image-max-inline-size
    --of-help-callout-page-dialog-padding-block-end
    --of-help-callout-page-dialog-padding-block-start
    --of-help-callout-page-dialog-padding-inline-end
    --of-help-callout-page-dialog-padding-inline-start

    --of-step-help-dialog-image-align-self

    --of-summary-header-row-gap
    --of-summary-progress-padding-block-start
    --of-summary-progress-padding-block-end

    --utrecht-page-header-padding-block-end
    --utrecht-page-header-padding-block-start
    --utrecht-page-header-padding-inline-end
    --utrecht-page-header-padding-inline-start
    --utrecht-page-content-padding-block-end
    --utrecht-page-content-padding-block-start
    --utrecht-page-content-padding-inline-end
    --utrecht-page-content-padding-inline-start


.. tip:: Let us `know <https://github.com/open-formulieren/open-forms/issues/new/choose>`_
   if there are additional tokens that should be listed here!

.. _NL Design System: https://nldesignsystem.nl/
