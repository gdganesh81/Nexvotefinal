exports.up = async function (knex) {
    await knex.schema.alterTable('communities', (table) => {
        table.boolean('is_private').defaultTo(false).notNullable();
    });

    await knex.schema.alterTable('community_members', (table) => {
        table.enum('status', ['pending', 'approved', 'rejected']).defaultTo('approved').notNullable();
        table.timestamp('approved_at');
        table.uuid('approved_by').references('id').inTable('users').onDelete('SET NULL');
    });

    await knex.schema.createTable('community_join_requests', (table) => {
        table.uuid('id').primary().defaultTo(knex.raw('gen_random_uuid()'));
        table.uuid('community_id').notNullable().references('id').inTable('communities').onDelete('CASCADE');
        table.uuid('user_id').notNullable().references('id').inTable('users').onDelete('CASCADE');
        table.text('message');
        table.enum('status', ['pending', 'approved', 'rejected']).defaultTo('pending').notNullable();
        table.timestamp('requested_at').defaultTo(knex.fn.now());
        table.timestamp('resolved_at');
        table.uuid('resolved_by').references('id').inTable('users').onDelete('SET NULL');
        table.timestamps(true, true);

        table.unique(['community_id', 'user_id']);
        table.index('community_id');
        table.index('user_id');
        table.index('status');
    });
};

exports.down = async function (knex) {
    await knex.schema.dropTableIfExists('community_join_requests');

    await knex.schema.alterTable('community_members', (table) => {
        table.dropColumn('status');
        table.dropColumn('approved_at');
        table.dropColumn('approved_by');
    });

    await knex.schema.alterTable('communities', (table) => {
        table.dropColumn('is_private');
    });
};
